# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверка разбора лога и расчёта состояния. Запуск: python -m unittest planner.test_core"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core  # noqa: E402
import logtext  # noqa: E402

DAY = '2026/11/11'


def gen(t, level, code, seed=1):
    return '%s %s 1000 abcd [DEBUG Client 1] Generating level %d area "%s" with seed %d' % (DAY, t, level, code, seed)


def src(t, name):
    return '%s %s 1000 abcd [INFO Client 1] [SCENE] Set Source [%s]' % (DAY, t, name)


def ascends(events):
    """Только события вознесения: каждый клик по дереву даёт ещё и событие passive."""
    return [e for e in events if e['type'] == 'ascend']


def lvl(t, n, cls='Чародейка'):
    return '%s %s 1000 abcd [INFO Client 1] : Герой (%s) достигает %d уровня' % (DAY, t, cls, n)


def reward(t, text):
    return '%s %s 1000 abcd [INFO Client 1] : Игрок Герой получил %s.' % (DAY, t, text)


def flt(t, fid, ok='true'):
    return ('%s %s 1000 abcd [INFO Client 1] [Item Filter] Finished reloading online filter %s. '
            'Result: %s. Hash: aa. Type: Normal. Message: ' % (DAY, t, fid, ok))


def flist(t, ids, status=200):
    """Список фильтров аккаунта, как его пишет игра, когда открывают выбор фильтра в настройках: запрос, ответ сервера,
    по строке на фильтр."""
    head = '%s %s 1000 abcd [%s Client 1] [Item Filter] '
    return ([head % (DAY, t, 'INFO') + 'Downloading online list',
             head % (DAY, t, 'INFO') + 'Online list returned status: %d' % status,
             head % (DAY, t, 'DEBUG') + 'Online list request resolved to: 127.0.0.1'] +
            [head % (DAY, t, 'INFO') + 'List contained online filter %s with hash: aa (local hash is: aa)' % f for f in ids])


def zone(t, level, code, name, seed=1):
    return [gen(t, level, code, seed), src(t, '(null)'), src(t, name)]


def ascend(t, node='AscendancySorceress3Small1'):
    return ('%s %s 1000 abcd [INFO Client 1] Successfully allocated passive skill id: %s, name: Дух'
            % (DAY, t, node))


# Повторяет начало настоящего забега: берег, город, Клирфелл, город, Клирфелл, босс, Грельвуд.
RUN_LINES = (
    zone('20:07:03', 1, 'G1_1', 'Берег реки')
    + [flt('20:07:04', 'base1')]
    + [lvl('20:09:17', 2)]
    + zone('20:09:28', 15, 'G1_town', 'Лагерь Клирфелл')
    + zone('20:10:55', 2, 'G1_2', 'Клирфелл')
    + [lvl('20:15:53', 3)]
    + zone('20:20:18', 15, 'G1_town', 'Лагерь Клирфелл')
    + ['%s 20:22:04 1000 abcd [INFO Client 1] : Указанный предмет уничтожен' % DAY]
    + zone('20:33:10', 2, 'G1_2', 'Клирфелл')
    + [reward('20:39:46', '+10% к сопротивлению [Resistances|холоду]')]
    + zone('20:40:07', 4, 'G1_4', 'Грельвуд')
)

# Продолжение того же забега: заглянули в заросли, новые копии Грельвуда, Красная Долина,
# смена фильтра, уровни, снова Грельвуд и уже всерьёз Мрачные заросли.
RUN_TAIL = (
    zone('20:40:40', 6, 'G1_6', 'Мрачные заросли', 9)
    + zone('20:40:45', 4, 'G1_4', 'Грельвуд')
    + [src('20:42:59', 'Акт 1'), src('20:45:36', 'Грельвуд')]
    + zone('20:46:19', 15, 'G1_town', 'Лагерь Клирфелл')
    + zone('20:46:32', 4, 'G1_4', 'Грельвуд', 2)
    + zone('20:49:14', 5, 'G1_5', 'Красная Долина')
    + [flt('21:01:42', 'simple1'), lvl('21:02:50', 4), lvl('21:09:17', 5)]
    + zone('21:13:41', 15, 'G1_town', 'Лагерь Клирфелл')
    + zone('21:20:14', 4, 'G1_4', 'Грельвуд', 3)
    + zone('21:20:41', 6, 'G1_6', 'Мрачные заросли', 9)
)

PLAN = {
    'title': 'тест',
    'slots': [{'id': 'weapon', 'name': 'Оружие'}, {'id': 'helmet', 'name': 'Шлем'}, {'id': 'amulet', 'name': 'Амулет'}],
    'steps': [
        {'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
        {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл', 'notes': ['Зачистка']},
        {'id': 'grelwood', 'zone': 'G1_4', 'name': 'Грельвуд'},
        {'id': 'tangle', 'zone': 'G1_6', 'name': 'Мрачные заросли'},
    ],
    'goals': [
        {'id': 'weapon-crossbow', 'slot': 'weapon', 'title': 'Арбалет', 'key': True, 'need': 'clearfell'},
        {'id': 'weapon-sceptre', 'slot': 'weapon', 'title': 'Скипетр', 'need': 'tangle', 'closeOn': 'equip'},
        {'id': 'helmet-any', 'slot': 'helmet', 'title': 'любой', 'any': True, 'soft': True, 'need': 'clearfell'},
        {'id': 'amulet-1', 'slot': 'amulet', 'title': 'Амулет 1', 'need': 'grelwood'},
        {'id': 'amulet-2', 'slot': 'amulet', 'title': 'Амулет 2', 'need': 'tangle'},
        {'id': 'skill-bomb', 'group': 'Навыки', 'title': 'Морозная бомба', 'need': 'clearfell'},
    ],
}

# Маршрут, где Грельвуд встречается дважды, а в заросли сначала только заглядывают.
ROUTE = {
    'title': 'маршрут',
    'slots': [{'id': 'weapon', 'name': 'Оружие'}],
    'filters': {'base1': {'name': 'Базовый'}, 'simple1': {'name': 'Простой', 'note': 'только арбалеты'}},
    'steps': [
        {'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
        {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл'},
        {'id': 'grelwood-1', 'zone': 'G1_4', 'also': ['G1_6'], 'name': 'Грельвуд'},
        {'id': 'redvale', 'zone': 'G1_5', 'name': 'Красная Долина', 'filter': 'simple1'},
        {'id': 'grelwood-2', 'zone': 'G1_4', 'name': 'Грельвуд, дерево'},
        {'id': 'tangle', 'zone': 'G1_6', 'name': 'Мрачные заросли'},
        {'id': 'cemetery', 'zone': 'G1_7', 'name': 'Кладбище Вечных'},
        {'id': 'ascension', 'zone': 'G2_13', 'name': 'Восхождение', 'far': True},
    ],
    'goals': [
        {'id': 'weapon-crossbow', 'slot': 'weapon', 'title': 'Арбалет', 'need': 'clearfell'},
        {'id': 'skill-flash', 'group': 'Навыки', 'title': 'Ослепляющая граната', 'heroLevel': 6, 'need': 'redvale'},
        {'id': 'gold', 'group': 'Ресурсы', 'title': '7000 золота', 'need': 'ascension'},
    ],
}


def say(t, who, text):
    return '%s %s 1000 abcd [INFO Client 1] %s: %s' % (DAY, t, who, text)


# Учебная таблица реплик игры (в программе — из каталога, log-<язык>.json.gz): код строки -> [текст, номера говорящих].
# «Дело сделано.» говорят двое — Асала и Уна: чужой голос с этим текстом не засчитывается.
TEXT = logtext.LogText({'npc': ['Асала', 'Скрытный', 'Яма', 'Навали', 'Сехема Асала', 'Уна'], 'msg': logtext.RU, 'say': {
    'AsalaDone': ['Дело сделано.', 0], 'AsalaDone2': ['Дело сделано.', 0], 'SehemaDone': ['Дело сделано.', 4],
    'UnaDone': ['Дело сделано.', 5],
    'HoodedPiece1': ['Теперь мы должны найти остальные. Поспеши.', 1],
    'YamaDefeat': ['<if:MS>{Ай! Хорошо, хорошо. Ты достоин.}<elif:FS>{Ай! Хорошо, хорошо. Ты достойна.}', 2],
    'NavaliDefeat': ['<if:MS>{Свершилось! Гость признан достойным!}<elif:FS>{Свершилось! Гостья признана достойной!}', 3],
    'YamaAtul': ['<i>{Атул!}', 2]},
    # тексты свойств (описания свойств игры): по ним строка награды находит код свойства
    'stat': {'base_cold_damage_resistance_%': ['{0:+d}% к сопротивлению холоду'],
             'mana_regeneration_rate_+%': ['{0}% повышение скорости регенерации маны',
                                           '{0}% понижение скорости регенерации маны'],
             'stun_threshold_+%': ['{0}% увеличение порога оглушения']}}, 'ru')


def build(lines, marks=(), plan=PLAN, moves=(), text=None, zone_levels=None, xp_exp=None, catalog=None, tiers=None):
    plan, problems = core.norm_plan(plan, catalog) if catalog is not None else core.norm_plan(plan)
    # как в программе: парсер ищет в чате только реплики, которых ждёт план; text — тексты лога языка клиента
    parser = core.LogParser(core.heard_ids(plan), text or TEXT)
    run = core.Run()
    for line in lines:
        for ev in parser.feed(line):
            if ev['type'] == 'start':
                run = core.Run(core.run_id(ev['ts']), ev['ts'])
            else:
                run.events.append(ev)
    last = max([e['ts'] for e in run.events] or [0])
    for i, (goal, status) in enumerate(marks):
        run.marks.append({'ts': last + 5000 + i, 'goal': goal, 'status': status})
    for i, step in enumerate(moves):
        run.moves.append({'ts': last + 9000 + i, 'step': step})
    return run, core.derive(plan, run, 0, zone_levels=zone_levels, xp_exp=xp_exp, tiers=tiers), problems


# Опыт обычного монстра по уровню 1…100 — таблица игры 0.5.5.10 (DefaultMonsterStats, столбец Experience). Правило
# мерки проверяется на ней, а не на каталоге: в день новой версии игры числа каталога сменятся, правило — нет.
EXP_05 = ([17, 18, 20, 24, 31, 43, 57, 75, 96, 120, 150, 181, 219, 261, 308, 358, 416, 482, 549, 623, 704, 796, 881, 968,
           1058, 1153, 1252, 1407, 1573, 1750, 1941, 2142, 2361, 2587, 2831, 3092, 3360, 3646, 3958, 4259, 4586, 4940,
           5279, 5652, 6045, 6466, 6909, 7390, 7894, 8439, 9018, 9641, 10300, 10997, 11751, 12546, 13393, 14302, 15267,
           16300, 17402, 18576, 19825, 21161, 21507, 23667, 26020, 28634, 31491, 34639, 38100, 41931, 46103, 50688,
           55765, 61373, 67522, 74226, 81664] + [100000] * 20 + [0])


def visited(code):
    return 'Visited-' + code


# Таблица зон игры 0.5.5.10 (WorldAreas), как её кладёт каталог: level — младший уровень, raise — флаги «+1» (столбец
# QuestFlags), enter — флаг входа (FlagOnEntered). В каталоге флаги — номера строк таблицы флагов; здесь — их имена из
# игры, для чтения. Острова — три из шести, лишняя зона Вакапану (G4_3_9) — для зоны ветки, которой нет ни в логе, ни
# в плане.
KETH_UP = [visited('G2_5_2'), visited('G2_7'), 'MastodonBossesKilled', 'TitanQuestBossKilled']
PITS_UP = [visited('G2_4_2'), visited('G2_4_3'), visited('G2_7'), 'ForsakenSonKilled', 'TitanQuestBossKilled']
TITANS_UP = [visited('G2_4_2'), visited('G2_4_3'), visited('G2_5_2'), 'MastodonBossesKilled', 'ForsakenSonKilled']
ZONE_TABLE = {
    'G1_7': {'level': 7}, 'G1_town': {'level': 15, 'town': True},
    'G1_8': {'level': 8, 'raise': [visited('G1_9')]}, 'G1_9': {'level': 8, 'raise': [visited('G1_8')]},
    'G2_4_1': {'level': 21, 'raise': KETH_UP}, 'G2_4_2': {'level': 22, 'raise': KETH_UP},
    'G2_4_3': {'level': 23, 'raise': KETH_UP},
    'G2_5_1': {'level': 21, 'raise': PITS_UP}, 'G2_5_2': {'level': 22, 'raise': PITS_UP},
    'G2_6': {'level': 21, 'raise': TITANS_UP}, 'G2_7': {'level': 22, 'raise': TITANS_UP},
    'G2_8': {'level': 28}, 'G2_town': {'level': 32, 'town': True},
    'G4_3_1': {'level': 46, 'raise': ['HallsOfDeadYamaDefeated', 'G4_7ScourgeKilled']},
    'G4_3_2': {'level': 47, 'raise': ['HallsOfDeadYamaDefeated', 'G4_7ScourgeKilled']},
    'G4_3_9': {'level': 47, 'raise': ['HallsOfDeadYamaDefeated', 'G4_7ScourgeKilled']},
    'G4_4_1': {'level': 46, 'raise': ['G4_3_2SirenBossKilled', 'G4_7ScourgeKilled']},
    'G4_4_2': {'level': 47, 'raise': ['G4_3_2SirenBossKilled', 'G4_7ScourgeKilled']},
    'G4_7': {'level': 46, 'raise': ['G4_3_2SirenBossKilled', 'HallsOfDeadYamaDefeated']},
}
for _code, _area in ZONE_TABLE.items():
    _area.setdefault('town', False)
    _area['enter'] = [visited(_code)]
ZONE_LEVELS = {c: a['level'] for c, a in ZONE_TABLE.items() if not a['town']}


class XpTest(unittest.TestCase):
    """Опыт за одно убийство, 100% — монстр уровня героя: опыт монстра по его уровню (таблица игры) × штраф за разрыв
    уровней (правило игры: вики PoE2 «Experience», § Level adjustment). Счётчик (их макет 2026-12-10,
    work/xp-mock/answer.png): «здесь → дальше по плану», лучшая из пройденных зон, цвет цифр и рамки."""

    def test_penalty_rule_of_the_game(self):
        # запас недокачки: 3 / 4 / 5 / 6 / 7 у героя 1–15 / 16–31 / 32–47 / 48–63 / 64+ (не растёт после 64)
        self.assertEqual([core.xp_range(n) for n in (1, 15, 16, 31, 32, 47, 48, 63, 64, 80, 100)],
                         [3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 7])
        # пример вики: герой 32, монстр 40 — запас до 37, разрыв 3: ((37 / (37 + 3^2.5))^1.3 = 63%
        self.assertEqual(core.xp_pct(32, 40), 63)
        # край запаса — без штрафа; уровнем выше — 96%, двумя — 80%; герой выше монстра — штраф с первого уровня
        self.assertEqual([core.xp_pct(27, z) for z in (27, 31, 32, 33, 26, 25)], [100, 100, 96, 80, 96, 80])
        # меньше 1% не бывает
        self.assertEqual(core.xp_pct(90, 40), 1)

    def test_experience_per_kill(self):
        kill = lambda h, z: core.xp_kill(h, z, EXP_05)   # noqa: E731
        # их ведьма 2026-12-10, герой 27: вровень — 100%; выше растёт (монстр жирнее), с зоны 33 штраф берёт своё;
        # зона 41 — 16%: штраф 4% × монстр 41-го в 3,66 раза жирнее 27-го
        self.assertEqual([kill(27, z) for z in (25, 26, 27, 29, 31, 32, 33, 34, 35, 36, 41)],
                         [68, 88, 100, 125, 155, 164, 152, 123, 91, 66, 16])
        # то же числом по определению: опыт монстра 32-го / 27-го × штраф (32 / 33)^1.3
        self.assertEqual(kill(27, 32), int(2142 / 1252 * (32 / 33) ** 1.3 * 100 + 1e-9))
        # вершина и начало потери нигде не записаны — следуют из таблицы и запаса: у героя 10 / 20 / 27 / 40 лучше всего
        # зона на 4 / 5 / 5 / 6 выше, меньше 100% — с 7 / 8 / 8 / 9 выше
        for hero, top, loss in ((10, 4, 7), (20, 5, 8), (27, 5, 8), (40, 6, 9)):
            self.assertEqual(max(range(hero, hero + 15), key=lambda z: kill(hero, z)) - hero, top, hero)
            self.assertEqual(next(z for z in range(hero + 1, 101) if kill(hero, z) < 100) - hero, loss, hero)
        # без таблицы мерка — только штраф; на 100-м уровне игра опыта не даёт (в таблице 0) — тоже только штраф
        self.assertEqual([core.xp_kill(27, z) for z in (27, 31, 32, 41)], [core.xp_pct(27, z) for z in (27, 31, 32, 41)])
        self.assertEqual(kill(100, 90), core.xp_pct(100, 90))

    def view(self, hero, zone, nxt, went=(), name='Здесь', off=False):
        return core.xp_view(hero, {'level': zone, 'name': name, 'code': 'G0'}, nxt and {'id': 'n', 'level': nxt},
                            [(n, lv, False) for n, lv in went], EXP_05, off=off)

    def test_counter(self):
        act2 = [('Путь скорби', 29), ('Шпили Дешара', 30)]
        none = {'here': None, 'next': None, 'then': None, 'best': None}
        # их забег, моменты макета. 21:53 «Захоронённые святилища», герой 20: 161% → 141% — падение 12% не горит; лучше
        # всего здесь — рамка зелёная
        v = self.view(20, 25, 26, [('Кет', 23)], name='Захоронённые святилища')
        self.assertEqual((v['here'], v['next']['pct'], v['mark'], v['best']['here'], v['frame']), (161, 141, none, True, 'green'))
        # 22:41 «Дредноут», герой 24: дальше 60% — красная, рамка жёлтая; «Путь скорби» 155% — на 20% выгоднее: зелёная
        v = self.view(24, 31, 33, act2, name='Дредноут')
        self.assertEqual((v['here'], v['next']['pct'], v['mark'], v['frame']),
                         (114, 60, {'here': None, 'next': 'bad', 'then': None, 'best': 'good'}, 'yellow'))
        self.assertEqual({k: v['best'][k] for k in ('name', 'pct', 'here')}, {'name': 'Путь скорби', 'pct': 155, 'here': False})
        # 22:47, герой 25: 146% → 86%; «Шпили Дешара» 158% — лучше, но меньше чем на 20%: без цвета
        v = self.view(25, 31, 33, act2, name='Дредноут')
        self.assertEqual((v['next']['pct'], v['mark'], v['best']['name'], v['frame']),
                         (86, {'here': None, 'next': 'bad', 'then': None, 'best': None}, 'Шпили Дешара', 'yellow'))
        # герой 26: 161% → 120% — падение 25%: красная; лучше всего здесь, но рамка жёлтая (плохо дальше — важнее)
        v = self.view(26, 31, 33, act2, name='Дредноут')
        self.assertEqual((v['next']['pct'], v['mark']['next'], v['best']['here'], v['frame']), (120, 'bad', True, 'yellow'))
        # герой 27: 155% → 152% — не горит; лучше всего здесь — зелёная
        self.assertEqual(self.view(27, 31, 33, act2, name='Дредноут')['frame'], 'green')
        # 00:31 «Вершина мерзости», герой 27: 16% → 13% — обе меньше 100%: красные, рамка красная; из пройденных
        # «Дредноут» 155%, «Занесённое песком болото» 152% — почти столько же и позже по пути
        went = act2 + [('Дредноут', 31), ('Занесённое песком болото', 33), ('Развалины в джунглях', 34)]
        v = self.view(27, 41, 42, went, name='Вершина мерзости')
        self.assertEqual((v['here'], v['next']['pct'], v['mark'], v['frame']),
                         (16, 13, {'here': 'bad', 'next': 'bad', 'then': None, 'best': 'good'}, 'red'))
        self.assertEqual((v['best']['name'], v['best']['pct']), ('Занесённое песком болото', 152))
        # 00:47 «Развалины в джунглях», герой 28: 149% → 121% (−19%); «Болото» 161% лучше, но срочного нет: без цвета
        v = self.view(28, 34, 35, went, name='Развалины в джунглях')
        self.assertEqual((v['mark'], v['best']['name'], v['frame']), (none, 'Занесённое песком болото', None))
        # 19:56 «Фрейторн», герой 12 — зона ниже героя: 76% красная; дальше «Замок Огам» 170% — зелёная; рамка красная
        v = self.view(12, 11, 15, [('Замок Огам', 15)], name='Фрейторн')
        self.assertEqual((v['here'], v['next']['pct'], v['mark'], v['best']['name'], v['frame']),
                         (76, 170, {'here': 'bad', 'next': 'good', 'then': None, 'best': 'good'}, 'Замок Огам', 'red'))
        # маршрут ведёт в зону ниже (19:20 «Супружеская гробница» → «Кладбище Вечных»): 273% → 183% — падение не горит,
        # тормозить незачем; так же — шаг, чей уровень в данных игры ниже настоящего (21:53 «Долина Титанов»: в данных 21)
        v = self.view(5, 9, 7, [('Кладбище Вечных', 7)], name='Супружеская гробница')
        self.assertEqual((v['here'], v['next']['pct'], v['mark']['next'], v['frame']), (273, 183, None, 'green'))
        self.assertEqual(self.view(20, 25, 21, [('Кет', 23)], name='Захоронённые святилища')['frame'], 'green')
        # зоны нет в плане: «дальше» нет — пометка; лучше всего здесь — зелёная
        v = self.view(17, 22, 23, [('Бесплодные земли мастодонтов', 21)], name='Бездна', off=True)
        self.assertEqual((v['here'], v['next'], v['off'], v['best']['here'], v['frame']), (180, None, True, True, 'green'))
        # карта: лучшая — пройденная карта (на странице — тиром), отмечена map
        v = core.xp_view(70, {'level': 74, 'name': 'Карта Б', 'code': 'MapAugury'}, None,
                         [('Карта А', 76, True), ('Клирфелл', 2, False)], EXP_05)
        self.assertEqual((v['best']['name'], v['best']['map'], v['next'], v['frame']), ('Карта А', True, None, None))
        # боевой зоны ещё не было
        self.assertIsNone(core.xp_view(5, None))

    def test_third_number(self):
        # их вопрос 2026-12-13: «когда второе число меньше, то не хватает еще одного числа, что там по плану… это
        # закономерность или план просто возвращается на карту перекачанным». Третье число — зона плана за «дальше»: когда
        # «дальше» меньше «здесь», а «здесь» не выше 120% или «дальше» не выше 100% (их правило: «если оба числа выше этих
        # порогов, то показывать 3 не нужно»). Цвет — по правилу «дальше», от «здесь»
        def view(hero, zone, nxt, then):
            v = core.xp_view(hero, {'level': zone, 'name': 'Здесь', 'code': 'G0'},
                             {'id': 'n', 'level': nxt, 'then': then and {'id': 't', 'level': then}}, [], EXP_05)
            return v['here'], v['next']['pct'], v['then'] and v['then']['pct'], v['mark']['then'], v['frame']
        # их забег сегодня, 09:47 «Стены замка», герой 15: «Фрейторн» ниже — 14%, за ним «Замок Огам» 100% (зелёная: на 20%
        # выше «здесь»); 08:13 «Супружеская гробница», герой 9: «Кладбище Вечных» 38%, за ним «Охотничьи угодья» 125%
        self.assertEqual(view(15, 14, 11, 15), (79, 14, 100, 'good', 'red'))
        self.assertEqual(view(9, 9, 7, 10), (100, 38, 125, 'good', 'green'))
        # «здесь» 174% выше порога, но «дальше» ровно 100% — третье есть (12-11 22:27 «Стены замка», герой 11); 189% выше
        # «здесь» меньше чем на 20% — без цвета
        self.assertEqual(view(11, 14, 11, 15), (174, 100, 189, None, 'green'))
        # оба выше порогов — падение не мешает, третьего нет, хотя там и меньше 100% (12-12 «Шпили Дешара», герой 25)
        self.assertEqual(view(25, 30, 31, 33), (158, 146, None, None, 'green'))
        # пороги: «здесь» ровно 120% — третье есть; 121% при «дальше» 110% — нет
        self.assertEqual(view(23, 25, 24, 26)[:3], (120, 109, core.xp_kill(23, 26, EXP_05)))
        self.assertEqual(view(22, 24, 23, 25)[:3], (121, 110, None))
        # третье красное (зона выше этой, меньше 100%) — рамка жёлтая: зелёная «всё хорошо» с красным числом врала бы
        self.assertEqual(view(10, 10, 9, 18), (100, 73, 53, 'bad', 'yellow'))
        # без падения — два числа, как было; зоны за «дальше» в плане нет — тоже два
        self.assertEqual(view(12, 12, 13, 14)[:3], (100, 120, None))
        self.assertEqual(view(9, 9, 7, None)[:3], (100, 38, None))

    def test_counter_on_maps(self):
        # их слова 2026-12-18: «я бегаю T1 и хочу видеть T2 а не следующий этап»; выбор «Б · без цвета» по макету
        # work/xp-mock/maps/maps.png. На картах — тир карты → тир выше; план (шаг впереди, пометка «вне плана», лучшая
        # пройденная зона) ни при чём: здесь «дальше» — шаг третьего восхождения с зоной 22 из данных игры, он не виден
        tiers = {64 + n: n for n in range(1, 17)}

        def view(hero, level, code='MapGreenhouse', **field):
            x = core.xp_view(hero, dict({'level': level, 'name': 'Оранжерея', 'code': code}, **field),
                             {'id': 'ascension-3', 'level': 22}, [('Колодец душ', 22, False), ('Карта', 76, True)],
                             EXP_05, off=True, maps=True, tiers=tiers, own={'MapWitheredWillow'})
            self.assertEqual((x['maps'], x['off'], x['then'], x['best']), (True, False, None, None))
            return x['tier'], x['here'], x['next'] and (x['next']['tier'], x['next']['pct']), x['mark'], x['frame']
        quiet = {'here': None, 'next': None, 'then': None, 'best': None}
        # моменты их забегов 0.5 на картах (числа — по таблице 0.5): T1 у героя 70 — меньше 100% оба, но карта ниже героя —
        # это не сигнал; T11 у 73 — рост на 11%; T15 у 85 — рост на 60%, и всё равно без цвета: защита раньше опыта
        self.assertEqual(view(66, 65), (1, 89, (2, 100), quiet, None))
        self.assertEqual(view(70, 65), (1, 30, (2, 43), quiet, None))
        self.assertEqual(view(73, 75), (11, 120, (12, 133), quiet, None))
        self.assertEqual(view(85, 79), (15, 33, (16, 53), quiet, None))
        # T16 — выше тира нет: одно число
        self.assertEqual(view(88, 80), (16, 24, None, quiet, None))
        # камень не по уровню: карта выше героя, а опыта меньше 100% — красная «здесь», рамка красная
        self.assertEqual(view(60, 80), (16, 23, None, dict(quiet, here='bad'), 'red'))
        # здесь хорошо, тир выше — уже выше героя и меньше 100%: красный он, рамка жёлтая
        self.assertEqual(view(55, 65), (1, 104, (2, 85), dict(quiet, next='bad'), 'yellow'))
        # зона не по камню — одно число без тира: Глубины бездны (зона внутри карты: код карты, уровень на 1 выше),
        # арена цитадели с базовым уровнем карты в данных, зона со своим уровнем, испытание с открытым атласом
        self.assertEqual(view(70, 66, side='Abyss_Depths')[:3], (None, 43, None))
        self.assertEqual(view(70, 65, 'MapUberBoss_JadeCitadel')[:3], (None, 30, None))
        self.assertEqual(view(70, 79, 'MapWitheredWillow')[:3], (None, 214, None))
        self.assertEqual(view(66, 22, 'G2_13'), (None, 0, None, quiet, None))
        # таблицы тиров нет — одно число; уровень вне таблицы — тоже
        x = core.xp_view(66, {'level': 65, 'name': 'К', 'code': 'MapA'}, None, [], EXP_05, maps=True)
        self.assertEqual((x['tier'], x['next']), (None, None))
        self.assertEqual(view(90, 82)[:3], (None, core.xp_kill(90, 82, EXP_05), None))
        # в кампании — как было: два числа, лучшая зона, пометка «вне плана»
        x = core.xp_view(20, {'level': 25, 'name': 'З', 'code': 'G2_1'}, None, [], EXP_05, off=True, tiers=tiers)
        self.assertEqual((x['maps'], x['tier'], x['off'], x['best']['here']), (False, None, True, True))

    def test_waystone_tiers(self):
        import gamedata
        # тир камня по уровню карты — из таблицы камней каталога
        cat = {'waystones': {'tiers': {'1': {'area': 65, 'name': 'Waystone (Tier 1)'}, '16': {'area': 80}, '2': {}}}}
        self.assertEqual(gamedata.waystone_tiers(cat), {65: 1, 80: 16})
        self.assertEqual((gamedata.waystone_tiers({}), gamedata.waystone_tiers(None)), ({}, {}))

    def test_step_ahead(self):
        steps = [{'id': 'a', 'zone': 'G1_1'}, {'id': 'b', 'zone': 'G1_town'}, {'id': 'c'},
                 {'id': 'd', 'zone': 'G1_2'}, {'id': 'maps', 'level': 65}]
        levels = {'G1_1': 1, 'G1_2': 2}
        maps = {'id': 'maps', 'level': 65}
        # город и шаг по событию уровня не имеют — пропускаются; этап карт — уровень из плана; then — зона плана за ней
        self.assertEqual(core.xp_ahead(steps, 0, levels), {'id': 'd', 'level': 2, 'then': maps})
        self.assertEqual(core.xp_ahead(steps, 3, levels), dict(maps, then=None))
        self.assertIsNone(core.xp_ahead(steps, 4, levels))
        self.assertEqual(core.xp_ahead(steps, None, levels), {'id': 'a', 'level': 1, 'then': {'id': 'd', 'level': 2}})
        # уровня зоны в данных нет — шаг пропускается
        self.assertEqual(core.xp_ahead(steps, 0, {}), dict(maps, then=None))
        # герой вернулся в пройденную зону: впереди у него зона текущего шага
        self.assertEqual(core.xp_ahead(steps, 3, levels, behind=True), {'id': 'd', 'level': 2, 'then': maps})
        # за «дальше» — другая зона: следующий шаг в той же зоне нового не скажет
        steps = [{'id': 'a', 'zone': 'G1_1'}, {'id': 'b', 'zone': 'G1_2'}, {'id': 'b2', 'zone': 'G1_2'},
                 {'id': 'c', 'zone': 'G1_3'}]
        self.assertEqual(core.xp_ahead(steps, 0, {'G1_1': 1, 'G1_2': 2, 'G1_3': 3})['then'], {'id': 'c', 'level': 3})

    def test_zone_level_by_the_game_rule(self):
        # их вопрос 2026-12-11 в Кет: «160 -> 144… сколько бы я уровней не взял следующий на шаг отстает». «Дальше» брал
        # младший уровень зоны из данных игры, а игра поднимает его: у зоны список флагов (WorldAreas.QuestFlags), каждый
        # поставленный — +1. Флаг ставит вход в зону или смерть босса; чей флаг босса — по устройству таблицы: ветка — зоны
        # с одинаковым списком, флаг стоит в списках всех веток семьи, кроме своей
        import gamedata
        rule = gamedata.zone_rule({'areas': ZONE_TABLE})
        self.assertEqual(rule['owner']['MastodonBossesKilled'], (frozenset({'G2_5_1', 'G2_5_2'}),))
        self.assertEqual(rule['owner']['G4_3_2SirenBossKilled'], (frozenset({'G4_3_1', 'G4_3_2', 'G4_3_9'}),))
        self.assertEqual(rule['enter'][visited('G2_5_2')], frozenset({'G2_5_2'}))

        def level(code, done, known=None):
            known = set(known if known is not None else done) | set(done)
            return core.zone_level_ahead(code, ZONE_TABLE[code]['level'], rule, frozenset(done), frozenset(known))
        # акт 1: вторая гробница — +1, как только вошли в первую (хватает захода за путевой точкой)
        self.assertEqual((level('G1_8', ['G1_7']), level('G1_8', ['G1_7', 'G1_9'])), (8, 9))
        # акт 2, их забег 2026-12-11: после Костяных ям Кет — 23 (посещены ямы, убиты мастодонты), Затерянный город — 24
        pits = ['G2_5_1', 'G2_5_2']
        self.assertEqual((level('G2_4_1', pits), level('G2_4_2', pits)), (23, 24))
        # в одних Бесплодных землях (ямы в плане есть, но ещё не пройдены): ни флага входа ям, ни их босса
        self.assertEqual(level('G2_4_1', ['G2_5_1'], known=['G2_5_2']), 21)
        # Долина Титанов после двух веток — 26 (в данных 21); Бесплодные земли после ветки Кет — 24 (герой 2026-05-29)
        keth = ['G2_4_1', 'G2_4_2', 'G2_4_3']
        self.assertEqual((level('G2_6', pits + keth), level('G2_5_1', keth)), (26, 24))
        # акт 4: вход на остров не в счёт — только пройденный остров (его босс; вторая зона острова — в плане)
        self.assertEqual((level('G4_4_1', ['G4_3_1'], known=['G4_3_2']), level('G4_4_1', ['G4_3_1', 'G4_3_2'])), (46, 47))
        # зона ветки, которой у героя нет ни в логе, ни в плане (в игре не встречается), ветку не держит; есть в плане — держит
        self.assertEqual(level('G4_4_1', ['G4_3_1', 'G4_3_2'], known=['G4_3_9']), 46)
        self.assertEqual(level('G4_7', ['G4_3_1', 'G4_3_2', 'G4_4_1', 'G4_4_2']), 48)
        # правила нет (каталог старше) или у зоны нет флагов — младший уровень, как раньше
        self.assertEqual(core.zone_level_ahead('G2_4_1', 21, {}, frozenset(pits), frozenset(pits)), 21)
        self.assertEqual(level('G2_8', pits + keth), 28)
        self.assertEqual(gamedata.zone_rule({'areas': {'G1_2': {'level': 2}}}), {})
        self.assertEqual(gamedata.zone_rule(None), {})

    def test_zone_rule_on_the_game_data(self):
        # каталог 0.5.5.10 (флаги — номерами строк таблицы флагов игры): уровни, которые игра давала их героям
        import gamedata
        import pinned
        cat = pinned.catalog(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        if cat is None or not any(a.get('raise') for a in cat['areas'].values()):
            self.skipTest('нужен каталог 0.5.5.10 с флагами зон')
        rule, levels = gamedata.zone_rule(cat), gamedata.zone_levels(cat)
        self.assertEqual(len(rule['raise']), 41)
        route = set()
        for code in levels:
            if code[:2] in ('G1', 'G2', 'G4', 'P1', 'P2', 'P3'):
                route.add(code)

        def level(code, done):
            return core.zone_level_ahead(code, levels[code], rule, frozenset(done), frozenset(route))
        pits, keth = ['G2_5_1', 'G2_5_2'], ['G2_4_1', 'G2_4_2', 'G2_4_3']
        # акт 1: Мавзолей после Гробницы — 9; акт 2: Кет после ям — 23, Долина Титанов после двух веток — 26
        self.assertEqual((level('G1_8', ['G1_9']), level('G2_4_1', pits), level('G2_6', pits + keth)), (9, 23, 26))
        # акт 4: Залы мёртвых после острова Вакапану (обе зоны) — 48; интерлюдия Кхари после Криара — +4 (58)
        whaka = ['G4_3_1', 'G4_3_2']
        kriar = ['P3_%d' % i for i in range(1, 8)]
        self.assertEqual((level('G4_4_2', whaka), level('P2_1', kriar)), (48, 58))

    def test_step_ahead_by_the_game_rule(self):
        import gamedata
        rule = gamedata.zone_rule({'areas': ZONE_TABLE})
        steps = [{'id': 'badlands', 'zone': 'G2_5_1'}, {'id': 'pits', 'zone': 'G2_5_2'},
                 {'id': 'caravan', 'zone': 'G2_town'}, {'id': 'keth', 'zone': 'G2_4_1'}, {'id': 'lost', 'zone': 'G2_4_2'},
                 {'id': 'shrines', 'zone': 'G2_4_3'}, {'id': 'titans', 'zone': 'G2_6', 'touch': [{'zone': 'G2_7'}]},
                 {'id': 'grotto', 'zone': 'G2_7'}, {'id': 'deshar', 'zone': 'G2_8'}]

        def ahead(pos, been, kept=None, behind=False):
            return core.xp_ahead(steps, pos, ZONE_LEVELS, behind, rule, frozenset(been), kept)
        pits, keth = ['G2_5_1', 'G2_5_2'], ['G2_4_1', 'G2_4_2', 'G2_4_3']
        lost, shrines = {'id': 'lost', 'level': 24}, {'id': 'shrines', 'level': 25}
        # их забег 2026-12-11: в Костяных ямах дальше Кет — 23 (было 21), в Кет дальше Затерянный город — 24 (было 22:
        # «160% → 144%»). Зона за «дальше» (then) — тем же правилом: зона «дальше» к ней уже пройдена
        self.assertEqual(ahead(1, pits), {'id': 'keth', 'level': 23, 'then': lost})
        self.assertEqual(ahead(3, pits + ['G2_4_1']), dict(lost, then=shrines))
        # в Захоронённых святилищах дальше Долина Титанов — 26: ветка Кет пройдена (её босс — здесь, до ухода); за ней
        # Грот — 27: Долина к нему пройдена
        self.assertEqual(ahead(5, pits + keth), {'id': 'titans', 'level': 26, 'then': {'id': 'grotto', 'level': 27}})
        # точка перехода текущего шага (Грот) впереди не в счёт: её берут, когда удобно; в Гроте уже были — в счёт
        self.assertEqual(ahead(6, pits + keth + ['G2_6']),
                         {'id': 'grotto', 'level': 27, 'then': {'id': 'deshar', 'level': 28}})
        self.assertEqual(ahead(7, pits + keth + ['G2_6', 'G2_7']), {'id': 'deshar', 'level': 28, 'then': None})
        # зона, которую игра ещё держит, — её уровень: вернётся туда же
        self.assertEqual(ahead(1, pits, kept={'G2_4_1': 21}), {'id': 'keth', 'level': 21, 'then': lost})
        # без правила — младший уровень из данных, как раньше
        self.assertEqual(core.xp_ahead(steps, 1, ZONE_LEVELS),
                         {'id': 'keth', 'level': 21, 'then': {'id': 'lost', 'level': 22}})
        # герой вернулся назад, а «дальше» — зона текущего шага: к зоне за ней пройдена и она (акт 1: в Гробнице ещё не
        # был — она 8, Мавзолей за ней уже 9)
        act1 = [{'id': 'cemetery', 'zone': 'G1_7'}, {'id': 'tomb', 'zone': 'G1_9'}, {'id': 'mausoleum', 'zone': 'G1_8'}]
        self.assertEqual(core.xp_ahead(act1, 1, ZONE_LEVELS, True, rule, frozenset(['G1_7'])),
                         {'id': 'tomb', 'level': 8, 'then': {'id': 'mausoleum', 'level': 9}})

    def test_level_of_a_boss_zone_ahead(self):
        # уровень боя у босса впереди (fight_zone_level): то же правило игры, а всё неизвестное — в сторону худшего. До
        # 25.12.2026 удары двадцати боссов актов 2, 4 и 6 считались на младшем уровне их зоны: в 94 из 122 входов их
        # забегов зона была выше
        import gamedata
        rule = gamedata.zone_rule({'areas': ZONE_TABLE})
        steps = [{'id': 'badlands', 'zone': 'G2_5_1'}, {'id': 'pits', 'zone': 'G2_5_2'}, {'id': 'keth', 'zone': 'G2_4_1'},
                 {'id': 'lost', 'zone': 'G2_4_2'}, {'id': 'shrines', 'zone': 'G2_4_3'},
                 {'id': 'titans', 'zone': 'G2_6', 'touch': [{'zone': 'G2_7'}]}, {'id': 'grotto', 'zone': 'G2_7'},
                 {'id': 'deshar', 'zone': 'G2_8'}]

        def fight(code, pos, been=(), plan=steps):
            k = next(i for i, s in enumerate(plan) if code in [s.get('zone')] + (s.get('also') or []))
            return core.fight_zone_level(plan, pos, k, code, ZONE_LEVELS, rule, frozenset(been))
        pits, keth = ['G2_5_1', 'G2_5_2'], ['G2_4_1', 'G2_4_2', 'G2_4_3']
        # с начала акта — по порядку плана: ямы первыми (22), Кет после них (23), Грот после обеих веток (27)
        self.assertEqual([fight(c, None) for c in ('G2_5_2', 'G2_4_1', 'G2_4_3', 'G2_7')], [22, 23, 25, 27])
        self.assertEqual([fight(c, 2, pits + ['G2_4_1']) for c in ('G2_4_3', 'G2_7')], [25, 27])
        # пошёл не по плану — уровень за ним: в Гроте уже был — Кет на единицу выше; ушёл из ям, не убив босса, и побывал
        # в ветке Кет — вернётся к боссу ям на зону выше
        self.assertEqual(fight('G2_4_1', 1, pits + ['G2_7']), 24)
        self.assertEqual(fight('G2_5_2', 4, pits + keth), 25)
        # зоны веток, которых в плане нет, — неизвестно, были ли: худший уровень; счётчик опыта такой флаг не считает
        alone = [{'id': 'keth', 'zone': 'G2_4_1'}, {'id': 'maps', 'level': 65}]
        self.assertEqual((fight('G2_4_1', None, plan=alone), core.step_zone_level(alone, None, 0, ZONE_LEVELS, rule)), (25, 21))
        # обе гробницы — один шаг: какая первая, план не говорит, — у обеих 9; своими шагами — 8 и 9
        both = [{'id': 'tombs', 'zone': 'G1_8', 'also': ['G1_9']}]
        self.assertEqual([fight(c, None, plan=both) for c in ('G1_8', 'G1_9')], [9, 9])
        order = [{'id': 'tomb', 'zone': 'G1_9'}, {'id': 'mausoleum', 'zone': 'G1_8'}]
        self.assertEqual([fight(c, None, plan=order) for c in ('G1_9', 'G1_8')], [8, 9])
        # текущий шаг герой пройдёт раньше следующих, хотя в его зону ещё не вошёл (шаг сменили кнопкой)
        self.assertEqual(fight('G1_8', 0, plan=order), 9)
        # зона не растёт или правила нет (каталог старше) — None: уровень скажет расчёт
        self.assertIsNone(fight('G2_8', None))
        self.assertIsNone(core.fight_zone_level(steps, None, 2, 'G2_4_1', ZONE_LEVELS, {}))

    def test_the_game_keeps_a_zone_for_a_while(self):
        # зону, из которой вышли меньше 10 минут назад, игра отдаёт ту же — с уровнем, с каким создала (их лог, 41 зона с
        # флагами: 94% возвратов до 10 минут — та же зона); дальше — новая по правилу
        ev = [{'type': 'zone', 'ts': 0, 'code': 'G1_7', 'level': 7}, {'type': 'zone', 'ts': 10, 'code': 'G1_9', 'level': 8},
              {'type': 'zone', 'ts': 15, 'code': 'G1_7', 'level': 7}, {'type': 'zone', 'ts': 80, 'code': 'G1_8', 'level': 9}]
        self.assertEqual(core.open_zones(ev, 110), {'G1_9': 8, 'G1_7': 7})       # зона, где герой, — не в счёт
        self.assertEqual(core.open_zones(ev, 15 + core.KEEP_SECONDS), {'G1_7': 7})
        self.assertEqual(core.open_zones([], 0), {})

    def test_counter_ahead_on_the_run(self):
        # их забег 2026-12-11, акт 1: Гробницу взяли за путевой точкой (8), Мавзолей — 9; назад в Гробницу через 9
        # минут — та же зона, 8; позже — новая, 9
        import gamedata
        steps = [dict(s) for s in ROUTE['steps'][:7]] + [
            {'id': 'mausoleum', 'zone': 'G1_8', 'name': 'Мавзолей претора'},
            {'id': 'tomb', 'zone': 'G1_9', 'name': 'Супружеская гробница'}]
        steps[6]['touch'] = [{'zone': 'G1_9', 'name': 'Супружеская гробница'}]
        plan, _ = core.norm_plan(dict(ROUTE, steps=steps, goals=ROUTE['goals'][:2]))
        rule = gamedata.zone_rule({'areas': ZONE_TABLE})

        def at(lines, clock, with_rule=True):
            parser, run = core.LogParser(), core.Run()
            for line in lines:
                for ev in parser.feed(line):
                    if ev['type'] == 'start':
                        run = core.Run(core.run_id(ev['ts']), ev['ts'])
                    else:
                        run.events.append(ev)
            view = core.derive(plan, run, core.line_ts('%s %s x' % (DAY, clock)), zone_levels=ZONE_LEVELS,
                               xp_exp=EXP_05, zone_rule=rule if with_rule else None)
            return view['step']['id'], view['xp']['next']['level']

        base = RUN_LINES + RUN_TAIL + zone('21:39:18', 7, 'G1_7', 'Кладбище Вечных')
        # на Кладбище точку Гробницы ещё не брали: Мавзолей — 8
        self.assertEqual(at(base, '21:40:00'), ('cemetery', 8))
        touched = base + zone('21:40:30', 8, 'G1_9', 'Супружеская гробница') + zone('21:40:35', 7, 'G1_7', 'Кладбище Вечных')
        self.assertEqual(at(touched, '21:41:00'), ('cemetery', 9))
        self.assertEqual(at(touched, '21:41:00', with_rule=False), ('cemetery', 8))      # без правила — как раньше
        inside = touched + zone('21:41:40', 9, 'G1_8', 'Мавзолей претора')
        self.assertEqual(at(inside, '21:49:00'), ('mausoleum', 8))     # Гробницу игра ещё держит
        self.assertEqual(at(inside, '21:52:00'), ('mausoleum', 9))     # 10 минут прошло — будет новая

    def test_view_of_the_run(self):
        # герой 2-го уровня в Клирфелле (зона 2); Грельвуд впереди по данным игры — зона 8: за убийство там 90% — меньше
        # 100%: красная, рамка жёлтая; лучше всего здесь
        _, view, _ = build(ACT1, zone_levels={'G1_1': 1, 'G1_2': 2, 'G1_4': 8, 'G1_6': 10}, xp_exp=EXP_05)
        self.assertEqual(view['step']['id'], 'clearfell')
        x = view['xp']
        self.assertEqual((x['here'], x['next'], x['mark']['next'], x['best']['here'], x['frame']),
                         (100, {'id': 'grelwood', 'level': 8, 'pct': 90}, 'bad', True, 'yellow'))
        # Грельвуд — зона 5: 172% — рост больше 20%: зелёная; лучше всего здесь — рамка зелёная
        _, view, _ = build(ACT1, zone_levels={'G1_1': 1, 'G1_2': 2, 'G1_4': 5}, xp_exp=EXP_05)
        self.assertEqual((view['xp']['mark']['next'], view['xp']['frame']), ('good', 'green'))
        # таблицы нет (каталог без неё) — только штраф: Грельвуд 8 — 21%
        _, view, _ = build(ACT1, zone_levels={'G1_1': 1, 'G1_2': 2, 'G1_4': 8})
        self.assertEqual((view['xp']['next']['pct'], view['xp']['frame']), (21, 'yellow'))

    def test_no_counter_while_the_step_waits(self):
        # их слова 2026-12-10: «когда временное переключение происходит (40 секунд) фрустрируют проценты… плашка с
        # процентами должна прятаться и показываться только пока состояние является определенным». Заход ждёт порога
        # (pending: шаг сменится сам, если герой останется) — счётчика нет; шаг сменился или герой ушёл — он снова есть
        steps = [dict(s) for s in ROUTE['steps'][:7]] + [
            {'id': 'mausoleum', 'zone': 'G1_8', 'also': ['G1_7'], 'name': 'Мавзолей претора'}]
        steps[6]['touch'] = [{'zone': 'G1_8', 'name': 'Мавзолей претора'}]
        plan, _ = core.norm_plan(dict(ROUTE, steps=steps, goals=ROUTE['goals'][:2]))

        def at(lines, clock):
            parser, run = core.LogParser(), core.Run()
            for line in lines:
                for ev in parser.feed(line):
                    if ev['type'] == 'start':
                        run = core.Run(core.run_id(ev['ts']), ev['ts'])
                    else:
                        run.events.append(ev)
            return core.derive(plan, run, core.line_ts('%s %s x' % (DAY, clock)), zone_levels={'G1_8': 8},
                               xp_exp=EXP_05)

        base = RUN_LINES + RUN_TAIL + zone('21:39:18', 7, 'G1_7', 'Кладбище Вечных')
        self.assertEqual(at(base, '21:44:00')['xp']['zone'], 7)
        # вошли в Мавзолей — точка перехода шага, идёт отсчёт: счётчика нет
        peek = base + zone('21:44:30', 9, 'G1_8', 'Мавзолей претора')
        view = at(peek, '21:44:40')
        self.assertEqual((view['step']['id'], view['pending']['id'], view['xp']), ('cemetery', 'mausoleum', None))
        # пробыли 40 секунд — шаг сменился, счётчик снова есть: здесь Мавзолей
        view = at(peek, '21:45:10')
        self.assertEqual((view['step']['id'], view['pending'], view['xp']['zone']), ('mausoleum', None, 9))
        # ушли раньше — шаг прежний, счётчик снова есть: здесь Кладбище, дальше Мавзолей
        view = at(peek + zone('21:44:45', 7, 'G1_7', 'Кладбище Вечных'), '21:44:50')
        self.assertEqual((view['step']['id'], view['pending'], view['xp']['zone'], view['xp']['next']['level']),
                         ('cemetery', None, 7, 8))

    def test_counter_on_maps_of_the_run(self):
        # их забег 2026-12-18 21:55: «Оранжерея» T1, герой 66, план — «Карты 1–5», за ним шаг третьего восхождения (зона
        # испытания в данных игры — 22), потом «Карты 6–10». Было «95% → 0% → 137%»: «дальше» — шаг испытания, третье
        # число — этап T6. Теперь «T1 → T2»; в убежище после карты счётчик тот же
        steps = [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
                 {'id': 'maps', 'zone': 'G_Endgame_Town', 'name': 'Выход на карты'},
                 {'id': 'maps-65', 'level': 65, 'name': 'Карты 1–5'},
                 {'id': 'ascension-3', 'zone': 'G2_13', 'name': 'Испытание Сехем · третье восхождение'},
                 {'id': 'maps-70', 'level': 70, 'name': 'Карты 6–10'}]
        plan = dict(PLAN, steps=steps, goals=[])
        tiers = {64 + n: n for n in range(1, 17)}
        grow = [lvl('20:%02d:%02d' % (30 + n // 60, n % 60), n) for n in range(2, 67)]
        lines = (zone('20:07:03', 1, 'G1_1', 'Берег реки') + grow
                 + zone('21:10:00', 65, 'G_Endgame_Town', 'Убежище в зиккурате') + zone('21:53:53', 65, 'MapGreenhouse', 'Оранжерея'))

        def xp(lines, **kw):
            _, view, problems = build(lines, plan=plan, zone_levels={'G2_13': 22}, xp_exp=EXP_05, **kw)
            self.assertEqual((problems, view['hero']['level'], view['step']['id']), ([], 66, 'maps-65'))
            x = view['xp']
            return x['maps'], x['tier'], x['here'], x['next'], x['then'], x['best'], x['frame']
        t2 = {'tier': 2, 'level': 66, 'pct': 100}
        self.assertEqual(xp(lines, tiers=tiers), (True, 1, 89, t2, None, None, None))
        self.assertEqual(xp(lines + zone('22:09:04', 65, 'G_Endgame_Town', 'Убежище в зиккурате'), tiers=tiers),
                         (True, 1, 89, t2, None, None, None))
        # без таблицы тиров (каталог без камней) — одно число, шага плана «дальше» всё равно нет
        self.assertEqual(xp(lines), (True, None, 89, None, None, None, None))


def goal(view, gid):
    tiles = view['slots'] + [t for st in view.get('stash', []) for t in st.get('tiles', [])]
    for s in tiles:
        for key in ('worn', 'bag', 'next', 'later'):
            if s[key] and s[key]['id'] == gid:
                return s[key]
    for grp in view['groups']:
        for g in grp['goals']:
            if g['id'] == gid:
                return g
            for c in g.get('children', []):
                if c['id'] == gid:
                    return c
    # части слотов (аффиксы) живут только в строках носителей
    rows = view.get('holders', []) + [r for st in view.get('stash', []) for r in st.get('rows', [])]
    for r in rows:
        for lad in ([r['base']] if r['base'] else []) + r['parts']:
            for key in ('have', 'bag', 'next', 'later'):
                if lad[key] and lad[key]['id'] == gid:
                    return lad[key]
    # вещь будущего периода слота (рюкзака нет) — цель на карточке своего шага
    for c in view.get('cards', []):
        for g in c.get('goals', []):
            if g['id'] == gid:
                return g
    return None


def upto(lines, marker):
    return lines[:lines.index(marker)]


class ParserTest(unittest.TestCase):
    def test_events_of_real_run_shape(self):
        run, view, problems = build(RUN_LINES)
        self.assertEqual(problems, [])
        self.assertEqual(run.id, '20261111-200703')
        kinds = [e['type'] for e in run.events]
        self.assertEqual(kinds, ['zone', 'filter', 'level', 'zone', 'zone', 'level', 'zone', 'zone', 'reward', 'zone'])
        self.assertEqual([e['name'] for e in run.events if e['type'] == 'zone'],
                         ['Берег реки', 'Лагерь Клирфелл', 'Клирфелл', 'Лагерь Клирфелл', 'Клирфелл', 'Грельвуд'])
        rew = [e for e in run.events if e['type'] == 'reward'][0]
        self.assertEqual(rew['text'], '+10% к сопротивлению холоду')

    def test_new_start_resets_run_and_carries_filter(self):
        lines = RUN_LINES + zone('21:00:00', 1, 'G1_1', 'Берег реки')
        run, view, _ = build(lines)
        self.assertEqual(run.id, '20261111-210000')
        self.assertEqual([e['type'] for e in run.events], ['filter', 'zone'])
        self.assertEqual(view['zone']['name'], 'Берег реки')
        self.assertEqual(view['filter']['id'], 'base1')

    def test_zone_without_generating_line(self):
        lines = RUN_LINES + [src('20:45:00', 'Клирфелл')]
        run, view, _ = build(lines)
        self.assertEqual(view['zone']['code'], 'G1_2')

    def test_world_map_lines_do_not_change_zone(self):
        lines = RUN_LINES + [src('20:42:59', 'Акт 1'), src('20:45:36', 'Грельвуд')]
        run, view, _ = build(lines)
        self.assertEqual(view['zone']['name'], 'Грельвуд')
        self.assertEqual(len([e for e in run.events if e['type'] == 'zone']), 6)

    def test_lines_without_date_are_ignored(self):
        self.assertEqual(core.LogParser().feed('просто текст'), [])
        self.assertEqual(core.LogParser().feed(''), [])

    def test_character_screen_starts_a_session(self):
        # Экран выбора персонажа игра пишет как сцену без имени: это граница сессии одного героя.
        parser = core.LogParser()
        self.assertEqual([e['type'] for e in parser.feed(src('22:00:00', '(unknown)'))], ['session'])
        # Счёт вознесений снимается и возвращается — вместе с героем, к забегу которого вернулись.
        parser.feed(ascend('22:01:00', 'AscendancySorceress3Small1'))
        state = parser.ascension_state()
        parser.set_ascension_state(None)
        self.assertEqual([e['n'] for e in ascends(parser.feed(ascend('22:02:00', 'AscendancySorceress3Small2')))], [1])
        parser.set_ascension_state(state)
        self.assertEqual(ascends(parser.feed(ascend('22:03:00', 'AscendancySorceress3Small2'))), [])
        self.assertEqual([e['n'] for e in ascends(parser.feed(ascend('22:04:00', 'AscendancySorceress3Small3')))], [2])
        # сама строка экрана забегу ничего не меняет
        _, view, _ = build(RUN_LINES + [src('20:41:00', '(unknown)')])
        self.assertEqual((view['zone']['name'], view['hero']['level']), ('Грельвуд', 3))

    def test_time_stops_while_the_hero_is_out_of_the_game(self):
        # Чистое время забега — без отрезков, когда героя не было в игре: вышел к списку героев (сцена
        # без имени) или игру закрыли (перед строкой запуска герой вышел не позже предыдущей строки).
        lines = (zone('20:00:00', 1, 'G1_1', 'Берег реки')
                 + zone('20:10:00', 2, 'G1_2', 'Клирфелл')
                 + [src('20:15:00', '(unknown)')]
                 + zone('20:45:00', 15, 'G1_town', 'Лагерь Клирфелл')
                 + ['%s 21:00:00 1000 abcd [INFO Client 1] обычная строка' % DAY,
                    '%s 23:00:00 ***** LOG FILE OPENING *****' % DAY]
                 + zone('23:05:00', 4, 'G1_4', 'Грельвуд'))
        run, view, _ = build(lines)
        self.assertEqual([e['type'] for e in run.events if e['type'] != 'zone'], ['leave', 'session', 'leave'])
        # 3 ч 05 мин по часам, из них вне игры 30 мин и 2 ч 05 мин
        self.assertEqual((view['run']['active'], view['run']['paused']), (1800, False))
        # шаги: на какой минуте чистого времени пришли и сколько провели
        self.assertEqual({c['id']: (c['at'], c['took']) for c in view['cards']},
                         {'riverbank': (0, 600), 'clearfell': (600, 1200), 'grelwood': (1800, 0), 'tangle': (None, None)})
        # герой снова вышел — время стоит
        _, view, _ = build(lines + [src('23:20:00', '(unknown)')])
        self.assertEqual((view['run']['active'], view['run']['paused']), (2700, True))
        self.assertEqual(next(c['took'] for c in view['cards'] if c['id'] == 'grelwood'), 900)
        # обычное закрытие игры видно сразу, по её собственной строке — запуска ждать не нужно;
        # та же фраза в чате (после имени) выходом не считается, а запуск после закрытия второй раз не считается
        closing = '%s 23:20:00 1000 abcd [INFO Client 1] Closing game gracefully' % DAY
        _, view, _ = build(lines + [say('23:10:00', 'Прохожий', 'Closing game gracefully'), closing])
        self.assertEqual((view['run']['active'], view['run']['paused']), (2700, True))
        run, view, _ = build(lines + [closing, '%s 23:50:00 ***** LOG FILE OPENING *****' % DAY])
        self.assertEqual([e['ts'] for e in run.events if e['type'] == 'leave'][-1], core.line_ts(closing))
        self.assertEqual(len([e for e in run.events if e['type'] == 'leave']), 3)
        # новый герой: прежний забег на этом заканчивается, у нового время с нуля
        fresh, view, _ = build(lines + zone('23:30:00', 1, 'G1_1', 'Берег реки'))
        self.assertEqual((fresh.id, view['run']['active']), ('20261111-233000', 0))

    def test_shop_over_the_game_is_no_exit(self):
        # Магазин поверх игры игра пишет той же сценой без имени, что и экран персонажей, а когда его закрыли — снова
        # сценой зоны героя, без строки генерации (журнал игры 2026-12-18 22:39 → 22:40; до новой зоны окон над игрой не
        # было). Герой вернулся туда же: он снова в игре, его время идёт, копия зоны — та же
        start = zone('20:00:00', 1, 'G1_1', 'Берег реки') + zone('20:10:00', 2, 'G1_2', 'Клирфелл', seed=7)
        shop = [src('20:15:00', '(unknown)'), src('20:15:40', 'Клирфелл')]
        parser = core.LogParser()
        events = [e for line in start + shop for e in parser.feed(line)]
        self.assertTrue(parser.in_game)
        self.assertEqual([(e['type'], e.get('code'), e.get('seed')) for e in events[-4:]],
                         [('zone', 'G1_2', '7'), ('leave', None, None), ('session', None, None), ('zone', 'G1_2', '7')])
        _, view, _ = build(start + shop + [lvl('20:20:00', 3)])
        self.assertEqual((view['run']['active'], view['run']['paused']), (1160, False))
        # между ними — сцены без зоны (атлас): то же
        parser = core.LogParser()
        for line in start + [src('20:15:00', '(unknown)'), src('20:15:05', 'Атлас'), src('20:15:09', '(null)')]:
            parser.feed(line)
        self.assertFalse(parser.in_game)
        self.assertEqual([e['type'] for e in parser.feed(src('20:15:10', 'Клирфелл'))], ['zone'])
        self.assertTrue(parser.in_game)
        # настоящий выход остаётся выходом: игру закрыли — сцена прежней зоны без генерации героя в игру не возвращает
        parser = core.LogParser()
        for line in start + [src('20:15:00', '(unknown)'),
                             '%s 20:15:05 1000 abcd [INFO Client 1] Closing game gracefully' % DAY,
                             '%s 21:00:00 ***** LOG FILE OPENING *****' % DAY]:
            parser.feed(line)
        self.assertEqual(parser.feed(src('21:00:05', 'Клирфелл')), [])
        self.assertFalse(parser.in_game)
        # возврат из магазина — не попытка карты: позже в Клирфелл пришли в новую копию, это не «начал заново»
        later = zone('20:20:00', 15, 'G1_town', 'Лагерь Клирфелл') + zone('20:30:00', 2, 'G1_2', 'Клирфелл', seed=9)
        run, _, _ = build(start + shop + later)
        self.assertEqual(core.restarts(run.events, [], run.started, core.line_ts(later[-1]))['G1_2']['again'], 0)
        # а выход к списку героев и вход в новую копию — попытка, как и прежде
        relog = [src('20:15:00', '(unknown)')] + zone('20:16:00', 2, 'G1_2', 'Клирфелл', seed=9)
        run, _, _ = build(start + relog)
        self.assertEqual(core.restarts(run.events, [], run.started, core.line_ts(relog[-1]))['G1_2']['again'], 1)

    def test_time_targets_for_step_act_and_stretch(self):
        # Цель по времени: у шага — из плана, у акта и отрезка — сумма целей их шагов. Отрезок — этап
        # билда: от одной смены направления до другой. passed — сколько план отводил на уже пройденные
        # шаги: по нему страница считает запас и отставание.
        steps = [dict(s) for s in PLAN['steps']]
        steps[0].update(target='5:00')
        steps[1].update(target='10:00')
        steps[2].update(target=90)
        steps[3].update(target='2:00')
        plan = dict(PLAN, steps=steps, timeWarn=0.5, stages=[{'id': 'start', 'name': 'До вознесения'}])
        lines = (zone('20:00:00', 1, 'G1_1', 'Берег реки') + zone('20:04:00', 2, 'G1_2', 'Клирфелл')
                 + zone('20:20:00', 4, 'G1_4', 'Грельвуд') + [lvl('20:21:00', 2)])
        _, view, problems = build(lines, plan=plan)
        self.assertEqual(problems, [])
        t = view['time']
        self.assertEqual((t['warn'], t['step']), (0.5, {'spent': 60, 'away': 0, 'target': 90, 'live': True, 'busy': None}))
        self.assertEqual({k: t['stretch'][k] for k in ('name', 'spent', 'target', 'passed', 'steps', 'done')},
                         {'name': 'До вознесения', 'spent': 1260, 'target': 1110, 'passed': 900, 'steps': 4, 'done': 2})
        self.assertEqual({k: t['act'][k] for k in ('name', 'spent', 'target', 'passed')},
                         {'name': 'Акт 1', 'spent': 1260, 'target': 1110, 'passed': 900})
        self.assertEqual([(a['name'], a['state'], a['done'], a['steps']) for a in view['acts']],
                         [('Акт 1', 'current', 2, 4)])
        self.assertEqual([c['target'] for c in view['cards']], [300, 600, 90, 120])
        # второй этап делит маршрут на два отрезка: у каждого свои шаги и своя сумма целей
        two = dict(plan, stages=[{'id': 'start', 'name': 'До вознесения'}, {'id': 'late', 'from': 'grelwood', 'name': 'После'}])
        t = build(lines, plan=two)[1]['time']
        self.assertEqual({k: t['stretch'][k] for k in ('name', 'spent', 'target', 'passed', 'steps', 'done')},
                         {'name': 'После', 'spent': 60, 'target': 210, 'passed': 0, 'steps': 2, 'done': 0})
        # Шаг без цели — и у его акта и отрезка цели нет: сумма целей части шагов — не цель пройти их целиком, а
        # время шага без цели шло бы в отставание. У самого шага и у отрезка, где цель есть у каждого шага, она остаётся.
        gap = [dict(s) for s in steps]
        del gap[3]['target']
        t = build(lines, plan=dict(two, steps=gap))[1]['time']
        self.assertEqual((t['step']['target'], t['stretch']['name'], t['stretch']['target'], t['act']['target'], t['act']['spent']),
                         (90, 'После', None, None, 1260))
        early = zone('20:00:00', 1, 'G1_1', 'Берег реки') + zone('20:04:00', 2, 'G1_2', 'Клирфелл')
        t = build(early, plan=dict(two, steps=gap))[1]['time']
        self.assertEqual((t['step']['target'], t['stretch']['name'], t['stretch']['target'], t['stretch']['passed'], t['act']['target']),
                         (600, 'До вознесения', 900, 300, None))
        # без целей и этапов в плане — время есть, целей и отрезка нет
        _, view, _ = build(lines)
        self.assertEqual((view['time']['step'], view['time']['stretch'], view['time']['act']['target']),
                         ({'spent': 60, 'away': 0, 'target': None, 'live': True, 'busy': None}, None, None))
        # кривая цель и прежнее поле отрезка на шаге — замечания к плану
        steps[3].update(target='пять минут', stretch='Потом')
        _, _, problems = build(lines, plan=dict(PLAN, steps=steps))
        self.assertEqual(problems, ['Шаг «tangle»: target — время вида 5:30 или 1:05:00',
                                    'Шаг «tangle»: поле stretch больше не читается — отрезок задаёт этап билда (stages)'])
        self.assertEqual([core.parse_clock(x) for x in ('5:30', '1:05:00', '75:00', 45, '5:75', '', None, True)],
                         [330, 3900, 4500, 45, None, None, None, None])

    def test_level_out_of_order_means_another_hero(self):
        # Уровни одного героя идут подряд: «9» после «3» — в забег попали события другого героя.
        _, view, _ = build(RUN_LINES)
        self.assertIsNone(view['stranger'])
        _, view, _ = build(RUN_LINES + [lvl('21:00:00', 9)])
        self.assertEqual((view['stranger']['level'], view['stranger']['after']), (9, 3))

    def test_only_the_awaited_line_of_the_chat_becomes_an_event(self):
        # Реплика персонажа игры выглядит в логе так же, как чат игроков, поэтому событием становится
        # только та, которую ждёт план, и в событии хранятся коды строк таблицы игры, а не строка лога.
        done = say('22:00:10', 'Сехема Асала', '<<set:F>><<set:S>><<set:FS>>Дело сделано.')
        self.assertEqual(core.LogParser().feed(done), [])
        self.assertEqual(core.LogParser(['SehemaDone']).feed(done), [])        # без таблицы реплик кода не узнать
        parser = core.LogParser(['SehemaDone'], TEXT)
        self.assertEqual([(e['type'], e['ids']) for e in parser.feed(done)], [('say', ['SehemaDone'])])
        # тот же текст есть и у других NPC: чужой голос не засчитывается
        self.assertEqual(parser.feed(say('22:00:11', 'Прохожий', 'Дело сделано.')), [])
        self.assertEqual(parser.feed(say('22:00:12', 'Сехема Асала', 'Никакой пощады!')), [])
        self.assertEqual(parser.feed(say('22:00:13', '#Прохожий', 'Сехема Асала: Дело сделано.')), [])
        # текст, который во всей игре есть только у ожидаемой строки, засчитывается и под другим именем:
        # голос тот же, а в логе бывает другое имя («Тихо, Чёрный претор» вместо Дрейвена)
        parser.watch = ['HoodedPiece1']
        line = say('22:00:14', 'Тень', '<<set:F>>Теперь мы должны найти остальные. Поспеши.')
        self.assertEqual([e['ids'] for e in parser.feed(line)], [['HoodedPiece1']])

    def test_failed_filter_load_is_not_current(self):
        run, view, _ = build(RUN_LINES + [flt('20:41:00', 'broken', 'false')])
        self.assertEqual(view['filter']['id'], 'base1')
        self.assertIn('Фильтр не загрузился: broken', [h['text'] for h in view['history']])

    def test_account_filter_list(self):
        """Какие фильтры есть в игре, говорит список фильтров аккаунта: игра пишет его, когда открывают выбор фильтра,
        по строке на фильтр сразу за ответом сервера. Список полон на первой строке после него или когда лог затих
        (settle); пока сервер не ответил, игра пишет и другие строки; список, который сервер не отдал, прежний не
        меняет; строка чата с теми же словами списком не становится."""
        parser = core.LogParser()
        self.assertIsNone(parser.account_filters)                       # списка в логе ещё не было
        lines = flist('21:00:00', ['aaaa1111', 'bbbb2222'])
        # до ответа сервера игра загрузила фильтр: это событие забега, а список ждёт ответа
        ev = [e for line in lines[:1] + [flt('21:00:00', 'aaaa1111')] + lines[1:] for e in parser.feed(line)]
        self.assertEqual([e['type'] for e in ev], ['filter'])
        self.assertIsNone(parser.account_filters)                       # строки списка ещё могут прийти
        self.assertEqual([e['type'] for e in parser.feed(lvl('21:00:05', 2))], ['level'])
        self.assertEqual(parser.account_filters, ('aaaa1111', 'bbbb2222'))
        # новый список заменяет прежний — когда лог затих, тоже
        for line in flist('21:10:00', ['bbbb2222']):
            parser.feed(line)
        self.assertEqual(parser.account_filters, ('aaaa1111', 'bbbb2222'))
        parser.settle()
        self.assertEqual(parser.account_filters, ('bbbb2222',))
        # у аккаунта нет фильтров — пустой список, а не «не известно»
        for line in flist('21:20:00', []) + [lvl('21:20:01', 3)]:
            parser.feed(line)
        self.assertEqual(parser.account_filters, ())
        # сервер списка не отдал — прежний остаётся
        for line in flist('21:30:00', ['cccc3333'], status=500) + [lvl('21:30:01', 4)]:
            parser.feed(line)
        self.assertEqual(parser.account_filters, ())
        # ответа ещё нет: затихший лог списка не трогает, ответ приходит позже
        parser.feed(flist('21:40:00', ['dddd4444'])[0])
        parser.settle()
        for line in flist('21:40:00', ['dddd4444'])[1:]:
            self.assertEqual(parser.feed(line), [])
        parser.settle()
        self.assertEqual(parser.account_filters, ('dddd4444',))
        # реплика в чате с теми же словами — не список
        fake = core.LogParser()
        for text in ('Downloading online list', 'Online list returned status: 200',
                     'List contained online filter eeee5555 with hash: aa (local hash is: aa)'):
            fake.feed('%s 21:50:00 1000 abcd [INFO Client 1] Шутник: [Item Filter] %s' % (DAY, text))
        fake.settle()
        self.assertIsNone(fake.account_filters)

    def test_first_ascendancy_node_is_the_ascension(self):
        # Взятие узла дерева восхождения пишется в лог; вознесение — первый такой узел забега.
        parser = core.LogParser()
        first = parser.feed(ascend('23:30:00'))
        self.assertEqual([e['type'] for e in first], ['passive', 'ascend'])   # клик по дереву и само вознесение
        self.assertEqual(ascends(parser.feed(ascend('23:30:05', 'AscendancySorceress3Notable2'))), [])
        # снятый узел и узел обычного дерева вознесением не считаются
        self.assertEqual(ascends(parser.feed(ascend('23:31:00').replace('allocated', 'unallocated'))), [])
        self.assertEqual(ascends(parser.feed(ascend('23:31:10', 'spirit12'))), [])
        # новый персонаж — новый отсчёт
        parser.feed(gen('23:40:00', 1, 'G1_1'))
        self.assertEqual([e['type'] for e in ascends(parser.feed(ascend('23:59:00')))], ['ascend'])

    def test_third_ascendancy_node_is_the_second_ascension(self):
        # Испытание даёт два очка восхождения. Третий взятый узел — уже второе вознесение (испытание
        # Хаоса), пятый — третье. Перекачка (сняли узел, взяли другой) новым вознесением не считается.
        parser = core.LogParser()
        node = lambda t, name, did='allocated': ascend(t, 'AscendancySorceress3' + name).replace('allocated', did)
        self.assertEqual([e.get('n') for e in ascends(parser.feed(node('08:43:13', 'Notable8')))], [1])
        self.assertEqual(ascends(parser.feed(node('08:43:14', 'Notable13'))), [])
        self.assertEqual(ascends(parser.feed(node('09:00:00', 'Notable13', 'unallocated'))), [])
        self.assertEqual(ascends(parser.feed(node('09:00:01', 'Notable5'))), [])
        second = parser.feed(node('20:07:52', 'Notable9'))
        self.assertEqual([(e['type'], e['n']) for e in ascends(second)], [('ascend', 2)])
        self.assertEqual(ascends(parser.feed(node('20:07:54', 'Notable16'))), [])
        self.assertEqual([e['n'] for e in ascends(parser.feed(node('23:00:00', 'Small1')))], [3])

    def test_a_node_that_costs_no_point_is_no_new_ascension(self):
        # Вариант узла выбора («Искательница путей» Следопыта) очка не стоит: взятый третьим, он — тот же первый поход, а
        # третий узел за очко — второй. Взят раньше платных — вознесение уже было.
        free = 'Notable8_1'

        def ns(*names):
            parser = core.LogParser(free=['AscendancyRanger3' + free])
            return [[e['n'] for e in ascends(parser.feed(ascend('08:00:0%d' % i, 'AscendancyRanger3' + x)))] for i, x in enumerate(names)]
        self.assertEqual(ns('Small8', 'Notable8_Choice_', free, 'Small9', 'Notable9', 'Small1'), [[1], [], [], [2], [], [3]])
        self.assertEqual(ns(free, 'Small8', 'Notable8_Choice_', 'Small9'), [[1], [], [], [2]])


def tree_click(t, node, name, did='allocated'):
    return ('%s %s 1000 abcd [INFO Client 1] Successfully %s passive skill id: %s, name: %s'
            % (DAY, t, did, node, name))


def tree_points(t):
    """Награда «+2 очка» приходит двумя строками в одну секунду: обычные очки и очки набора оружия."""
    return ['%s %s 1000 abcd [INFO Client 1] : Вы получили очков пассивных умений: 2.' % (DAY, t),
            '%s %s 1000 abcd [INFO Client 1] : Вы получили 2 очка пассивных умений для набора оружия.' % (DAY, t)]


# Дерево: две версии. Какая действует, говорят этапы билда: первый — с самого начала, второй —
# с Красной Долины (как перекачка после вознесения).
TREE = dict(ROUTE, stages=[
    {'id': 'start', 'name': 'До вознесения', 'tree': 'start'},
    {'id': 'after', 'from': 'redvale', 'name': 'После вознесения', 'tree': 'minions'},
], tree={'phases': [
    {'id': 'start', 'name': 'До вознесения', 'nodes': [
        {'id': 'spells18', 'name': 'Урон чарами'},
        {'id': 'intelligence11', 'name': 'Характеристика', 'kind': 'attribute', 'attr': 'инт'},
        {'id': 'notable1', 'name': 'Необузданная мощь', 'kind': 'notable'},
        {'id': 'cold2', 'name': 'Урон от стихий'},
        {'id': 'cold3', 'name': 'Урон от стихий'}]},
    {'id': 'minions', 'name': 'После вознесения', 'nodes': [
        {'id': 'spells18', 'name': 'Урон чарами'},
        {'id': 'minion1', 'name': 'Урон приспешников'},
        {'id': 'minion2', 'name': 'Урон приспешников'}]},
]})


class TreeTest(unittest.TestCase):
    def test_log_tells_every_tree_click_and_the_points(self):
        parser = core.LogParser()
        ev = parser.feed(tree_click('20:10:00', 'jewel_slot1969', 'Гнездо для [Jewel|самоцвета]'))
        self.assertEqual(ev, [{'type': 'passive', 'ts': ev[0]['ts'], 'op': 'take', 'id': 'jewel_slot1969',
                               'name': 'Гнездо для самоцвета'}])
        ev = parser.feed(tree_click('20:10:05', 'jewel_slot1969', 'Гнездо для [Jewel|самоцвета]', 'unallocated'))
        self.assertEqual([(e['type'], e['op'], e['id']) for e in ev], [('passive', 'drop', 'jewel_slot1969')])
        # награда: две строки в одну секунду — обычные очки и очки набора оружия; награда для целей одна
        a, b = tree_points('20:11:00')
        self.assertEqual([(e['type'], e.get('n'), e.get('weapon')) for e in parser.feed(a)],
                         [('points', 2, False), ('reward', None, None)])
        self.assertEqual([(e['type'], e.get('n'), e.get('weapon')) for e in parser.feed(b)], [('points', 2, True)])

    def test_queue_and_free_points(self):
        # герой 3 уровня: два очка за уровни; дерева ещё не трогал
        _, view, problems = build(RUN_LINES, plan=TREE)
        self.assertEqual(problems, [])
        t = view['tree']
        self.assertEqual((t['phase'], t['taken'], t['total'], t['free'], t['extra']), ('До вознесения', 0, 5, 2, 0))
        self.assertEqual([(n['id'], n['kind'], n['attr']) for n in t['next']][:3],
                         [('spells18', 'small', None), ('intelligence11', 'attribute', 'инт'), ('notable1', 'notable', None)])
        # взял два узла по плану: очков не осталось, очередь сдвинулась
        lines = RUN_LINES + [tree_click('20:41:00', 'spells18', 'Урон чарами'),
                             tree_click('20:41:02', 'intelligence11', 'Характеристика')]
        t = build(lines, plan=TREE)[1]['tree']
        self.assertEqual((t['taken'], t['free'], [n['id'] for n in t['next']]), (2, 0, ['notable1', 'cold2', 'cold3']))
        # награда «+2 очка» даёт два обычных очка; очки набора оружия в счёт не идут
        t = build(lines + tree_points('20:42:00'), plan=TREE)[1]['tree']
        self.assertEqual(t['free'], 2)
        # повторный «взят» уже взятого узла счёт не меняет; узел сверх очков — второй на очке набора оружия: своего очка
        # не ест (test_weapon_set_point_is_two_nodes_for_one_point)
        extra = lines + tree_points('20:42:00') + [
            tree_click('20:43:00', 'notable1', 'Необузданная мощь'), tree_click('20:43:01', 'cold2', 'Урон от стихий'),
            tree_click('20:43:02', 'cold3', 'Урон от стихий'), tree_click('20:43:03', 'cold3', 'Урон от стихий')]
        t = build(extra, plan=TREE)[1]['tree']
        self.assertEqual((t['taken'], t['total'], t['free'], t['next']), (5, 5, 0, []))
        # узлы восхождения в дерево не входят: у них свои очки
        t = build(lines + [ascend('20:44:00')], plan=TREE)[1]['tree']
        self.assertEqual((t['taken'], t['free']), (2, 0))
        # узлы дерева атласа игра пишет той же строкой — в дерево героя они тоже не входят:
        # ни в свободные очки, ни в «лишнее»; что взято в атласе, страница знает отдельно
        atlas = lines + tree_points('20:42:00') + [
            tree_click('20:45:00', 'AtlasEssenceNotable2', 'Заточённые чудища'),
            tree_click('20:45:01', 'AtlasGenericSmall71', 'Шанс появления Сущностей'),
            tree_click('20:45:02', 'AtlasGenericSmall71', 'Шанс появления Сущностей', 'unallocated')]
        view = build(atlas, plan=TREE)[1]
        self.assertEqual((view['tree']['taken'], view['tree']['free'], view['tree']['extra'], len(view['tree']['have'])), (2, 2, 0, 2))
        a = view['atlas']
        self.assertEqual(a['have'], ['AtlasEssenceNotable2'])
        # плана атласа в билде нет: раздел всё равно отдаётся — что взято, видно и без плана; версии целиком
        # страница маршрута не получает: их правят на странице «Билд»
        self.assertEqual((a['open'], a['plan'], a['now'], a['total'], a['extra']), (True, [], None, 0, 1))
        # игра 1.0: узлы основного дерева атласа названы по цвету карт («White…», «Yellow…», «Red…») — это тоже узлы
        # атласа, а не дерева героя (12.12.2026: клик по такому узлу уходил в дерево героя «лишним», в атласе — «взято 0»)
        new = lines + tree_points('20:42:00') + [
            tree_click('20:45:00', 'WhiteAzmeriSpiritNotable', 'Узел белых карт'),
            tree_click('20:45:01', 'YellowAzmeriSpiritNotable', 'Узел жёлтых карт'),
            tree_click('20:45:02', 'RedCityNotable1', 'Гражданские беспорядки')]
        view = build(new, plan=TREE)[1]
        self.assertEqual((view['tree']['taken'], view['tree']['free'], view['tree']['extra'], len(view['tree']['have'])), (2, 2, 0, 2))
        self.assertEqual(view['atlas']['have'], ['WhiteAzmeriSpiritNotable', 'YellowAzmeriSpiritNotable', 'RedCityNotable1'])
        self.assertNotIn('versions', a)
        self.assertNotIn('names', a)

    def test_weapon_set_point_is_two_nodes_for_one_point(self):
        """Правило игры (подсказка окна дерева 1.0): «Одно очко умения для набора оружия можно вложить одновременно в два
        разных пассивных умения» — в наборе I и в наборе II; своих очков очки набора не добавляют. Лог пишет оба узла
        одинаковой строкой «взят», набора не называет. Узел, взятый, когда свободных очков по счёту нет, — второй на очке
        набора: своего очка не ест. Свободных очков по счёту никогда не больше, чем в игре; вложил все — ровно как в игре."""
        free = lambda more: build(more, plan=TREE)[1]['tree']['free']
        # 3 уровень и книга: 4 очка; два общих узла, потом набор I — «Необузданная мощь», «Урон от стихий» (cold3), набор
        # II — «Урон от стихий» (cold2), «Урон приспешников» (minion1): 4 узла за 2 очка. В игре свободных очков 0
        lines = RUN_LINES + [tree_click('20:41:00', 'spells18', 'Урон чарами'),
                             tree_click('20:41:02', 'intelligence11', 'Характеристика')] + tree_points('20:42:00') + [
            tree_click('20:43:00', 'notable1', 'Необузданная мощь'), tree_click('20:43:01', 'cold2', 'Урон от стихий'),
            tree_click('20:43:02', 'cold3', 'Урон от стихий'), tree_click('20:43:03', 'minion1', 'Урон приспешников')]
        self.assertEqual(free(lines), 0)
        # новые уровни: в игре 1, потом 2 свободных очка (до правки было 0 и 0 — окно «куда вложить очки» не открывалось)
        lines += [lvl('20:50:00', 4)]
        self.assertEqual(free(lines), 1)
        lines += [lvl('21:00:00', 5)]
        self.assertEqual(free(lines), 2)
        # взял общий узел — осталось 1; повторный «взят» уже взятого узла счёт не меняет
        lines += [tree_click('21:01:00', 'minion2', 'Урон приспешников'), tree_click('21:01:01', 'cold2', 'Урон от стихий')]
        self.assertEqual(free(lines), 1)
        # сбросил пару (по узлу из каждого набора) — в игре очко вернулось: 2. Чей узел в каком наборе, лог не говорит:
        # счёт не больше игры
        lines += [tree_click('21:02:00', 'cold3', 'Урон от стихий', 'unallocated'),
                  tree_click('21:02:01', 'minion1', 'Урон приспешников', 'unallocated')]
        self.assertLessEqual(free(lines), 2)
        # снова взял пару (1 очко) и общий узел (1 очко): в игре 0 — и по счёту 0
        lines += [tree_click('21:03:00', 'cold3', 'Урон от стихий'), tree_click('21:03:01', 'minion1', 'Урон приспешников'),
                  tree_click('21:03:02', 'notable2', 'Узел')]
        self.assertEqual(free(lines), 0)
        lines += [lvl('21:10:00', 6)]
        self.assertEqual(free(lines), 1)
        # забег начался не с нового героя (узлы, взятые до лога, неизвестны): узел сверх очков — как прежде, счёт не
        # угадывает
        self.assertEqual(free(RUN_LINES[3:] + lines[len(RUN_LINES):]), 0)

    def test_ascendancy_node_gives_a_tree_point(self):
        """Узел восхождения «Очко пассивных умений» (Оракул, Следопыт, Мастер оружия) даёт обычное очко дерева; строки об
        очке в логе нет — счёт берёт его от взятого узла (plan.ascTreePoints, данные игры). Взят — очко свободно сразу и окно
        «куда вложить очки» открывается (gainAt); снят — очка нет. Вместе с очками наборов оружия (tree_riders)."""
        plan = dict(TREE, ascTreePoints={'AscendancyDruid1Small1': 1})
        oracle = lambda t, did='allocated': tree_click(t, 'AscendancyDruid1Small1', 'Очко пассивных умений', did)   # noqa: E731
        at = lambda line: core.LogParser().feed(line)[0]['ts']   # noqa: E731
        tree = lambda more, p=plan: build(more, plan=p)[1]['tree']   # noqa: E731
        lines = RUN_LINES + [tree_click('20:41:00', 'spells18', 'Урон чарами'),
                             tree_click('20:41:02', 'intelligence11', 'Характеристика')]
        self.assertEqual(tree(lines)['free'], 0)
        lines += [oracle('20:42:00')]
        t = tree(lines)
        self.assertEqual((t['free'], t['gainAt']), (1, at(oracle('20:42:00'))))
        # снял узел — очка нет; время получения очков то же
        t = tree(lines + [oracle('20:42:30', 'unallocated')])
        self.assertEqual((t['free'], t['gainAt']), (0, at(oracle('20:42:00'))))
        # вложил очко — 0; книга и две пары узлов наборов (4 узла за 2 очка) — 0; новый уровень — 1
        lines += [tree_click('20:43:00', 'notable1', 'Необузданная мощь')]
        self.assertEqual(tree(lines)['free'], 0)
        lines += tree_points('20:44:00') + [
            tree_click('20:44:10', 'cold2', 'Урон от стихий'), tree_click('20:44:11', 'cold3', 'Урон от стихий'),
            tree_click('20:44:12', 'minion1', 'Урон приспешников'), tree_click('20:44:13', 'minion2', 'Урон приспешников')]
        self.assertEqual(tree(lines)['free'], 0)
        lines += [lvl('20:50:00', 4)]
        self.assertEqual(tree(lines)['free'], 1)
        # таблицы нет (данных игры нет) — очка узла программа не знает, как прежде
        self.assertEqual(tree(RUN_LINES + [tree_click('20:41:00', 'spells18', 'Урон чарами'),
                                           tree_click('20:41:02', 'intelligence11', 'Характеристика'), oracle('20:42:00')],
                              TREE)['free'], 0)

    def test_page_knows_when_new_points_came(self):
        """Очки дерева приходят с новым уровнем и с наградой «+N очков» — их время (gainAt) страница берёт для окна
        «куда вложить очки». Очки набора оружия, клики по дереву и снятые узлы (очко вернулось) времени не меняют."""
        at = lambda line: core.LogParser().feed(line)[0]['ts']
        t = build(RUN_LINES, plan=TREE)[1]['tree']
        self.assertEqual((t['gainAt'], t['free']), (at(lvl('20:15:53', 3)), 2))
        lines = RUN_LINES + tree_points('20:42:00')
        t = build(lines, plan=TREE)[1]['tree']
        self.assertEqual((t['gainAt'], t['free']), (at(tree_points('20:42:00')[0]), 4))
        # взял узел, потом снял его: очко вернулось, но нового не пришло
        lines += [tree_click('20:43:00', 'spells18', 'Урон чарами'),
                  tree_click('20:43:30', 'spells18', 'Урон чарами', 'unallocated'),
                  '%s 20:44:00 1000 abcd [INFO Client 1] : Вы получили 2 очка пассивных умений для набора оружия.' % DAY]
        t = build(lines, plan=TREE)[1]['tree']
        self.assertEqual((t['gainAt'], t['free']), (at(tree_points('20:42:00')[0]), 4))
        t = build(lines + [lvl('20:50:00', 4)], plan=TREE)[1]['tree']
        self.assertEqual((t['gainAt'], t['free']), (at(lvl('20:50:00', 4)), 5))
        # герой ещё не получал очков — времени нет
        self.assertIsNone(build(RUN_LINES[:2], plan=TREE)[1]['tree']['gainAt'])

    def test_atlas_plan_is_a_tree_of_its_own(self):
        """Дерево атласа записано в билде разделом atlas — версии с порядком узлов, как у дерева героя.
        Что взято, пишет лог (id узлов начинаются с Atlas). Очков свободных не считаем: игра их не пишет."""
        nodes = [{'id': 'AtlasGenericSmall71', 'name': 'Шанс появления Сущностей'},
                 {'id': 'AtlasEssenceNotable2', 'name': 'Заточённые чудища', 'kind': 'notable'},
                 {'id': 'AtlasBreachSmall16', 'name': 'Объём крови улья'}]
        plan = dict(TREE, atlas={'phases': [
            {'id': 'a1', 'name': 'Атлас', 'nodes': nodes},
            {'id': 'a2', 'name': 'Позже', 'nodes': nodes[:1]},
            {'id': 'bad', 'name': 'Мимо', 'nodes': nodes[:1] + nodes[:1]}]},
            stages=[dict(TREE['stages'][0], atlas='a1'), dict(TREE['stages'][1], atlas='a2'),
                    {'id': 'lost', 'from': 'tangle', 'name': 'Мимо', 'atlas': 'nope'}])
        lines = RUN_LINES + [tree_click('20:41:10', 'AtlasGenericSmall71', 'Шанс появления Сущностей'),
                             tree_click('20:41:15', 'AtlasRitualSmall4', 'Увеличение дани')]
        _, view, problems = build(lines, plan=plan)
        self.assertEqual(problems, ['Атлас, версия «bad»: узел «AtlasGenericSmall71» записан дважды',
                                    'Этап «lost»: версии атласа «nope» в билде нет'])
        a = view['atlas']
        # до шага «Красная Долина» действует первая версия; в кампании атлас ещё не открыт,
        # но взятые узлы (их пишет лог) открывают его сами
        self.assertEqual((a['now'], a['phase'], a['total'], a['taken'], a['extra'], a['open']), ('a1', 'Атлас', 3, 1, 1, True))
        self.assertEqual([(n['id'], n['kind']) for n in a['plan']],
                         [('AtlasGenericSmall71', 'small'), ('AtlasEssenceNotable2', 'notable'), ('AtlasBreachSmall16', 'small')])
        self.assertEqual(a['have'], ['AtlasGenericSmall71', 'AtlasRitualSmall4'])
        # дерево героя от узлов атласа не меняется
        self.assertEqual((view['tree']['taken'], view['tree']['extra']), (0, 0))
        # без единого узла атлас открывает первая зона после кампании
        _, view, _ = build(RUN_LINES, plan=plan)
        self.assertFalse(view['atlas']['open'])
        _, view, _ = build(RUN_LINES + zone('23:00:00', 65, 'G_Endgame_Town', 'Убежище в зиккурате'), plan=plan)
        self.assertTrue(view['atlas']['open'])

    def test_maps_start_where_the_atlas_opens(self):
        """Шаг на картах — с зоной после кампании (убежище, карта) или по уровню зоны (этапы карт); с первого
        такого шага у героя есть атлас. В маршруте без карт его нет."""
        self.assertIsNone(core.endgame_from(ROUTE['steps']))
        steps = ROUTE['steps'] + [{'id': 'maps', 'zone': 'G_Endgame_Town'}, {'id': 'maps-65', 'level': 65}]
        self.assertEqual(core.endgame_from(steps), len(ROUTE['steps']))
        self.assertEqual(core.endgame_from(ROUTE['steps'] + [{'id': 'maps-65', 'level': 65}]), len(ROUTE['steps']))

    def test_stages_that_reach_the_maps(self):
        """Атлас есть только на картах: версию атласа может назвать этап, который доходит до карт, — действует хотя бы
        на одном шаге с первого шага на картах. Этап последнего шага доходит всегда (забег идёт дальше маршрута);
        маршрута нет — где карты, не видно: доходят все."""
        steps = ROUTE['steps'] + [{'id': 'maps', 'zone': 'G_Endgame_Town'}, {'id': 'maps-70', 'level': 70}]
        end = core.endgame_from(steps)
        stage = lambda i, at=None: dict({'id': i, 'name': i}, **({'from': at} if at else {}))   # noqa: E731
        reach = lambda st, s=steps: core.buildstage.on_maps({'steps': s, 'stages': st}, core.endgame_from(s))  # noqa: E731
        self.assertEqual(reach([stage('one')]), {0})                                     # один этап с начала — доходит
        self.assertEqual(reach([stage('camp'), stage('late', 'redvale')]), {1})          # «late» с Красной Долины — доходит
        self.assertEqual(reach([stage('camp'), stage('maps', 'maps')]), {1})             # кончается шагом перед картами — нет
        self.assertEqual(reach([stage('camp'), stage('t1', 'maps'), stage('t6', 'maps-70')]), {1, 2})
        self.assertEqual(reach([stage('camp'), stage('late', 'tangle')], ROUTE['steps']), {1})   # маршрут без карт
        self.assertEqual(core.buildstage.on_maps({'steps': [], 'stages': [stage('a'), stage('b', 'x')]}, None), {0, 1})
        self.assertEqual(core.buildstage.on_maps({'steps': steps, 'stages': []}, end), set())

    def test_atlas_version_acts_from_the_maps(self):
        """Этап начат в кампании и идёт до карт: его версия атласа действует с его первого шага на картах. В кампании
        плана атласа на странице нет; на картах (или когда герой уже брал узлы атласа) — есть."""
        nodes = [{'id': 'AtlasGenericSmall71', 'name': 'Шанс появления Сущностей'}]
        plan = dict(TREE, steps=ROUTE['steps'] + [{'id': 'maps', 'zone': 'G_Endgame_Town', 'name': 'Выход на карты'}],
                    stages=[dict(TREE['stages'][0], atlas='a1')], atlas={'phases': [{'id': 'a1', 'name': 'Атлас', 'nodes': nodes}]})
        _, view, problems = build(RUN_LINES, plan=plan)
        self.assertEqual((problems, view['atlas']['now'], view['atlas']['plan']), ([], None, []))
        a = build(RUN_LINES + zone('23:00:00', 65, 'G_Endgame_Town', 'Убежище в зиккурате'), plan=plan)[1]['atlas']
        self.assertEqual((a['now'], a['phase'], [n['id'] for n in a['plan']], a['open']), ('a1', 'Атлас', ['AtlasGenericSmall71'], True))
        # узел атласа, взятый в этом забеге, — герой уже на картах, даже если шаг маршрута ещё нет
        a = build(RUN_LINES + [tree_click('20:41:10', 'AtlasGenericSmall71', 'Шанс появления Сущностей')], plan=plan)[1]['atlas']
        self.assertEqual((a['now'], a['taken']), ('a1', 1))

    def test_atlas_late_by_stage(self):
        """Очков атласа лог не пишет — темп задаёт этап: версия атласа этапа — то, что взять к его концу. На следующем
        этапе узел из версии прошлого этапа (если та версия другая), которого план ждёт и сейчас, а он не взят,
        опаздывает. Новые узлы этапа не опаздывают; узел цели с условием — тоже (срок у цели свой); этап, который
        атлас не менял, опоздания не даёт."""
        nodes = [{'id': 'AtlasA1', 'name': 'Первый'}, {'id': 'AtlasA2', 'name': 'Второй', 'kind': 'notable'},
                 {'id': 'AtlasA3', 'name': 'Третий'}, {'id': 'AtlasB1', 'name': 'Бездна'}, {'id': 'AtlasA4', 'name': 'Снят'}]
        plan = dict(TREE, goals=ROUTE['goals'] + [{'id': 'take-third', 'title': 'Третий', 'node': 'AtlasA3'}],
                    stages=[dict(TREE['stages'][0], atlas='a1'), dict(TREE['stages'][1], atlas='a2')],
                    atlas={'phases': [{'id': 'a1', 'name': 'Первые', 'nodes': nodes[:3] + nodes[4:]},
                                      {'id': 'a2', 'name': 'Дальше', 'nodes': nodes[:4]}]})
        lines = RUN_LINES + [tree_click('20:41:10', 'AtlasA1', 'Первый')]
        # первый этап: опаздывать нечему
        _, view, problems = build(lines, plan=plan)
        self.assertEqual((problems, view['atlas']['now'], view['atlas']['late']), ([], 'a1', []))
        # второй этап (с Красной Долины): «Второй» был в версии первого этапа и не взят — опаздывает; «Третий» ждёт
        # своей цели; «Бездна» — новый узел этапа; «Снят» из плана убран — его не ждут
        later = lines + zone('20:50:00', 6, 'G1_5', 'Красная Долина')
        a = build(later, plan=plan)[1]['atlas']
        self.assertEqual((a['now'], a['late']), ('a2', ['AtlasA2']))
        self.assertEqual(build(later + [tree_click('20:51:00', 'AtlasA2', 'Второй')], plan=plan)[1]['atlas']['late'], [])
        # второй этап атлас не меняет — версия та же, её срок не прошёл
        same = dict(plan, stages=[dict(TREE['stages'][0], atlas='a2'), TREE['stages'][1]])
        a = build(later, plan=same)[1]['atlas']
        self.assertEqual((a['now'], a['late']), ('a2', []))

    def test_atlas_fold_takes_the_league_by_time_and_checks_the_paths(self):
        """Атлас общий у героев одной лиги: взятое — свои клики, клики героев той же лиги и отметки игрока.
        Клики идут по времени (герои одной лиги играют и вперемешку), снятый узел уходит. Узел берут только
        рядом со взятым или с корнем: клик не рядом со взятым — в атласе есть взятое, которого лог не знает."""
        near = {'R': {'A'}, 'A': {'R', 'B'}, 'B': {'A', 'C'}, 'C': {'B', 'D'}, 'D': {'C'}}
        geo = {'near': near, 'roots': {'R'}, 'names': {'B': 'Бэ'}}

        def click(ts, nid, run=None, op='take'):
            return dict({'type': 'passive', 'ts': ts, 'op': op, 'id': nid, 'name': nid.lower()}, **({'run': run} if run else {}))
        own = [click(30, 'C')]
        # без атласа лиги — только свои клики, и первый же не рядом со взятым
        f = core.atlas_fold(own, geo)
        self.assertEqual((list(f['taken']), f['src'], f['gaps']), (['C'], {'C': None}, [{'id': 'C', 'name': 'c', 'run': None}]))
        # без данных атласа проверки нет — как было
        self.assertEqual(core.atlas_fold(own)['gaps'], [])
        # клики героя той же лиги: до своих и после (вперемешку); отменённый сразу клик снимает узел
        league = dict(geo, clicks=[click(10, 'A', 'r1'), click(20, 'B', 'r1'), click(40, 'D', 'r1'), click(41, 'D', 'r1', 'untake')])
        f = core.atlas_fold(own, league)
        self.assertEqual((list(f['taken']), f['src'], f['gaps']), (['A', 'B', 'C'], {'A': 'r1', 'B': 'r1', 'C': None}, []))
        # отметка игрока — раньше всех кликов; узел, взятый кликом лога, — уже не отметка
        f = core.atlas_fold(own + [click(50, 'D')], dict(geo, marks=['A', 'B']))
        self.assertEqual((f['taken'], f['src'], f['gaps']),
                         ({'A': 'A', 'B': 'Бэ', 'C': 'c', 'D': 'd'}, {'A': 'hand', 'B': 'hand', 'C': None, 'D': None}, []))
        f = core.atlas_fold([click(5, 'A')], dict(geo, marks=['A']))
        self.assertEqual(f['src'], {'A': None})

    def test_atlas_clicks_belong_to_the_hero_named_by_the_log(self):
        """Клик по атласу — того героя, которого называют строки той же сессии (уровень, гибель), а не забега, куда
        попало событие; клик до первой строки с именем — того же героя (в сессии он один); после гибели — не в счёт
        (погибший в «Хардкоре» кликает уже по атласу обычной лиги); имя погибшего у нового персонажа — новая жизнь; в
        сессии, где имени нет, — герой, которого забег называл последним."""
        def lv(ts, name, level):
            return {'type': 'level', 'ts': ts, 'name': name, 'cls': 'К', 'level': level}

        def die(ts, name):
            return {'type': 'death', 'ts': ts, 'name': name}

        def out(ts):
            return {'type': 'leave', 'ts': ts}

        def click(ts, nid):
            return {'type': 'passive', 'ts': ts, 'op': 'take', 'id': nid, 'name': nid}
        r1 = [lv(1, 'А', 2), lv(2, 'А', 60), click(3, 'Atlas1'), out(4)]
        r2 = [lv(10, 'Б', 2), die(11, 'Б'), out(12),
              click(13, 'Atlas2'), lv(14, 'А', 61), click(15, 'Atlas3'), out(16),     # «А» доигрывает в забеге «Б»
              click(17, 'Atlas4'), out(18),                                         # без имени — последний названный, «А»
              lv(20, 'А', 62), die(21, 'А'), click(22, 'Atlas5'), out(23)]          # после гибели — не в счёт
        r3 = [lv(30, 'Б', 2), click(31, 'Atlas6')]                                  # новый персонаж с именем погибшего
        lives, run_life = core.atlas_lives([('r1', r1), ('r2', r2), ('r3', r3)])
        self.assertEqual(run_life, {'r1': 'r1', 'r2': 'r2', 'r3': 'r3'})
        self.assertEqual({k: (x['name'], [c['id'] for c in x['clicks']], x['died']) for k, x in lives.items()},
                         {'r1': ('А', ['Atlas1', 'Atlas2', 'Atlas3', 'Atlas4'], 21), 'r2': ('Б', [], 11),
                          'r3': ('Б', ['Atlas6'], None)})
        self.assertEqual([(c['run'], c['in']) for c in lives['r1']['clicks']],
                         [('r1', 'r1'), ('r1', 'r2'), ('r1', 'r2'), ('r1', 'r2')])
        # уровень ниже прежнего у живого имени — тоже новый персонаж (прежнего удалили)
        lives, _ = core.atlas_lives([('r1', r1), ('r4', [lv(40, 'А', 2), click(41, 'Atlas7')])])
        self.assertEqual({k: [c['id'] for c in x['clicks']] for k, x in lives.items()}, {'r1': ['Atlas1'], 'r4': ['Atlas7']})

    def test_atlas_groups_by_the_word_and_by_the_rule_of_the_game(self):
        """Кто с кем в одном атласе. Без слова игрока герой продолжает атлас, если его клики сами по себе не сходятся,
        а поверх ровно одного атласа сходятся без разрыва (узел берут только рядом со взятым). Сошлось с двумя — лог не
        решает. Слово игрока важнее лога. skip — герой, для которого считают, из чего он выбирает: его слово и его
        клики не в счёт. Отметки игрока (взятое до лога) — часть атласа."""
        near = {'R': {'A', 'X'}, 'A': {'R', 'B'}, 'B': {'A', 'C'}, 'C': {'B'}, 'X': {'R', 'Y'}, 'Y': {'X'}}
        geo = {'near': near, 'roots': {'R'}, 'names': {}}

        def life(name, *clicks):
            return {'name': name, 'died': None,
                    'clicks': [{'type': 'passive', 'ts': ts, 'op': 'take', 'id': n, 'name': n, 'run': name} for ts, n in clicks]}
        lives = {'p': life('П', (1, 'A'), (2, 'B')), 'q': life('Q', (5, 'C')), 'n': life('N', (6, 'X')), 'm': life('M', (7, 'Y'))}
        # «Q» взял C — он только рядом с B «П»: атлас «П»; «N» взял X рядом с корнем — лог не решает; «M» взял Y рядом с X «N»
        g = core.atlas_groups(lives, {}, geo)
        self.assertEqual((g['of']['q'], g['of']['n'], g['of']['m'], g['how']), ('p', 'n', 'n', {'q': 'log', 'm': 'log'}))
        # слово игрока важнее лога: «новый» — свой атлас; «N как у П» — и «M» с ними
        g = core.atlas_groups(lives, {'q': ''}, geo)
        self.assertEqual((g['of']['q'], g['how']['q']), ('q', 'word'))
        g = core.atlas_groups(lives, {'n': 'p'}, geo)
        self.assertEqual((g['of']['n'], g['of']['m'], g['how']['n'], g['how']['m']), ('p', 'p', 'word', 'log'))
        # skip: о «Q» не решают — ни слово, ни лог
        g = core.atlas_groups(lives, {'q': 'n'}, geo, skip='q')
        self.assertEqual((g['of']['q'], 'q' in g['how'], g['of']['m']), ('q', False, 'n'))
        # клик сходится поверх двух атласов — лог не решает
        two = {'p': life('П', (1, 'A')), 'q': life('Q', (2, 'A')), 'z': life('Z', (5, 'B'))}
        g = core.atlas_groups(two, {}, geo)
        self.assertEqual((g['of']['z'], g['how']), ('z', {}))
        # отметка игрока — тоже взятое: без неё C «Q» ни к чему не примыкает
        two = {'p': life('П', (1, 'A')), 'q': life('Q', (5, 'C'))}
        self.assertEqual(core.atlas_groups(two, {}, geo)['of']['q'], 'q')
        self.assertEqual(core.atlas_groups(two, {}, geo, marks={'p': ['B']})['of']['q'], 'p')

    def test_atlas_taken_before_the_hero_is_taken(self):
        """Взятое до героя (клики героев того же атласа, отметки игрока) взято на странице: в счёте «взято N из M»,
        на карте (have), в цели-узле; откуда каждый узел — before; сколько взял сам герой и сколько отметил
        игрок — own и hand."""
        nodes = [{'id': 'AtlasA1', 'name': 'Первый'}, {'id': 'AtlasA2', 'name': 'Второй', 'kind': 'notable'},
                 {'id': 'AtlasA3', 'name': 'Третий'}, {'id': 'AtlasA4', 'name': 'Четвёртый'}]
        plan = dict(TREE, goals=ROUTE['goals'] + [{'id': 'take-second', 'title': 'Второй', 'node': 'AtlasA2'}],
                    stages=[dict(TREE['stages'][0], atlas='a1'), TREE['stages'][1]],
                    atlas={'phases': [{'id': 'a1', 'name': 'Атлас', 'nodes': nodes}]})
        run, view, problems = build(RUN_LINES + [tree_click('20:41:10', 'AtlasA3', 'Третий')], plan=plan)
        self.assertEqual(problems, [])
        a = view['atlas']
        self.assertEqual((a['taken'], a['own'], a['hand'], a['have'], a['before'], a['gaps']), (1, 1, 0, ['AtlasA3'], {}, []))
        self.assertNotEqual(goal(view, 'take-second')['urgency'], 'done')
        prev = [{'type': 'passive', 'ts': 1, 'op': 'take', 'id': i, 'name': n, 'run': 'r1'}
                for i, n in (('AtlasA1', 'Первый'), ('AtlasA2', 'Второй'), ('AtlasX9', 'Вне плана'))]
        view = core.derive(core.norm_plan(plan)[0], run, 0, atlas_league={'clicks': prev, 'marks': ['AtlasA4']})
        a = view['atlas']
        self.assertEqual((a['taken'], a['total'], a['own'], a['hand'], a['extra']), (4, 4, 1, 1, 1))
        self.assertEqual(a['have'], ['AtlasA4', 'AtlasA1', 'AtlasA2', 'AtlasX9', 'AtlasA3'])
        self.assertEqual(a['before'], {'AtlasA4': 'hand', 'AtlasA1': 'r1', 'AtlasA2': 'r1', 'AtlasX9': 'r1'})
        self.assertEqual(goal(view, 'take-second')['urgency'], 'done')

    def test_map_gets_the_whole_phase_and_the_default_attribute(self):
        """Карте нужен весь порядок этапа и всё взятое; атрибут узла «Характеристика» — общий для дерева,
        если у самого узла он не назван."""
        nodes = TREE['tree']['phases'][0]['nodes'][:2] + [
            {'id': 'attributes13', 'name': 'Характеристика', 'kind': 'attribute'},
            {'id': 'attributes14', 'name': 'Характеристика', 'kind': 'attribute', 'attr': 'сил'}]
        plan = dict(ROUTE, stages=[{'id': 's', 'name': 'Старт', 'tree': 'start'}],
                    tree={'attr': 'инт', 'phases': [{'id': 'start', 'name': 'Начало', 'nodes': nodes}]})
        lines = RUN_LINES + [tree_click('20:41:00', 'spells18', 'Урон чарами'), tree_click('20:41:02', 'other7', 'Чужой узел')]
        t = build(lines, plan=plan)[1]['tree']
        self.assertEqual([(n['id'], n['attr']) for n in t['plan']],
                         [('spells18', None), ('intelligence11', 'инт'), ('attributes13', 'инт'), ('attributes14', 'сил')])
        self.assertEqual((t['have'], t['extra']), (['spells18', 'other7'], 1))

    def test_next_phase_asks_to_drop_what_it_does_not_have(self):
        lines = RUN_LINES + [tree_click('20:41:00', 'spells18', 'Урон чарами'),
                             tree_click('20:41:02', 'intelligence11', 'Характеристика')]
        # дошли до шага, с которого действует второй этап: общий узел остаётся, лишний надо снять
        lines += RUN_TAIL[:9] + zone('20:49:14', 5, 'G1_5', 'Красная Долина')
        _, view, _ = build(lines, plan=TREE)
        t = view['tree']
        self.assertEqual(view['step']['id'], 'redvale')
        self.assertEqual((t['phase'], t['taken'], t['total'], t['extra'], t['free']), ('После вознесения', 1, 3, 1, 0))
        self.assertEqual([n['id'] for n in t['next']], ['minion1', 'minion2'])
        # снял лишний узел — очко освободилось, лишнего нет
        t = build(lines + [tree_click('20:50:00', 'intelligence11', 'Характеристика', 'unallocated')], plan=TREE)[1]['tree']
        self.assertEqual((t['extra'], t['free']), (0, 1))

    def test_node_of_a_goal_waits_for_the_goal(self):
        """Узел, взять который — отдельная цель со своим условием (поле node у цели), по очереди очков
        не берут: в очередь он не идёт, страница получает его отдельно — названием цели.
        Взят узел в игре — цель закрылась сама."""
        goals = ROUTE['goals'] + [{'id': 'take-power', 'title': 'Необузданная мощь (Raw Power)', 'node': 'notable1'}]
        plan = dict(TREE, goals=goals)
        lines = RUN_LINES + [tree_click('20:41:00', 'spells18', 'Урон чарами')]
        _, view, problems = build(lines, plan=plan)
        self.assertEqual(problems, [])
        t = view['tree']
        # одно очко свободно, но узел цели в очереди не стоит — ни первым, ни вообще
        self.assertEqual((t['free'], [n['id'] for n in t['next']]), (1, ['intelligence11', 'cold2', 'cold3']))
        self.assertEqual(t['held'], [{'id': 'notable1', 'name': 'Необузданная мощь (Raw Power)', 'kind': 'notable',
                                      'goal': 'take-power'}])
        self.assertEqual((t['taken'], t['total']), (1, 5))
        g = goal(view, 'take-power')
        self.assertEqual((g['urgency'], g['auto'], g['locked']), ('seek', True, False))
        # взял узел в игре: он больше не ждёт, цель отмечена логом
        _, view, _ = build(lines + [tree_click('20:42:00', 'notable1', 'Необузданная мощь')], plan=plan)
        t = view['tree']
        self.assertEqual((t['held'], t['taken'], [n['id'] for n in t['next']]), ([], 2, ['intelligence11', 'cold2', 'cold3']))
        g = goal(view, 'take-power')
        self.assertEqual((g['urgency'], g['locked']), ('done', True))
        # этап, где этого узла нет, его и не держит; у атласа — то же поле
        self.assertEqual(view['atlas']['held'], [])
        atlas = dict(plan, goals=goals + [{'id': 'take-beasts', 'title': 'Заточённые чудища', 'node': 'AtlasEssenceNotable2'}],
                     stages=[dict(TREE['stages'][0], atlas='a1'), TREE['stages'][1]],
                     atlas={'phases': [{'id': 'a1', 'name': 'Атлас', 'nodes': [
                         {'id': 'AtlasGenericSmall71', 'name': 'Шанс появления Сущностей'},
                         {'id': 'AtlasEssenceNotable2', 'name': 'Заточённые чудища', 'kind': 'notable'}]}]})
        # (атлас есть только на картах: план атласа действует, когда герой вышел на карты)
        maps = lines + zone('20:42:30', 65, 'G_Endgame_Town', 'Убежище в зиккурате')
        _, view, problems = build(maps, plan=atlas)
        self.assertEqual(problems, [])
        self.assertEqual([(h['id'], h['goal']) for h in view['atlas']['held']], [('AtlasEssenceNotable2', 'take-beasts')])
        _, view, _ = build(maps + [tree_click('20:43:00', 'AtlasEssenceNotable2', 'Заточённые чудища')], plan=atlas)
        self.assertEqual((view['atlas']['held'], goal(view, 'take-beasts')['urgency']), ([], 'done'))
        # в плане: node — строка, и у узла одна цель
        bad = dict(TREE, goals=goals + [{'id': 'twin', 'title': 'Двойник', 'node': 'notable1'},
                                        {'id': 'empty', 'title': 'Пусто', 'node': ''}])
        self.assertEqual(core.norm_plan(bad)[1], ['Цели «take-power» и «twin» привязаны к одному узлу дерева',
                                                  'Цель «empty»: node — id узла дерева, как в логе игры'])

    def test_stages_are_checked(self):
        """Этапы билда: шаг начала (у первого его нет — он действует с самого начала) и то, что этап
        меняет целиком: версия дерева, база защиты, атрибуты, статы. Кривой параметр отбрасывается —
        этап остаётся; этапы стоят по порядку шагов маршрута."""
        plan, problems = core.norm_plan(dict(TREE, stages=[
            {'id': 'start', 'name': 'Старт', 'tree': 'start', 'kind': 'str_armour', 'attrs': ['str'],
             'stats': ['life', {'id': 'es', 'cap': 6000}]},
            {'id': 'late', 'from': 'redvale', 'tree': 'minions', 'kind': 'int_armour', 'attrs': []},
            {'id': 'late', 'from': 'tangle', 'kind': 'int_armour'},
            {'id': 'same', 'from': 'redvale', 'kind': 'dex_armour'},
            {'id': 'lost', 'from': 'nowhere', 'kind': 'dex_armour'},
            {'id': 'early', 'from': 'clearfell', 'tree': 'nope', 'kind': '', 'attrs': 'str', 'stats': ['life', 'life', 7]},
            {'kind': 'str_armour'}]))
        self.assertEqual(problems, ['Этап «late» записан дважды',
                                    'Этап «same»: с шага «redvale» уже начинается другой этап',
                                    'Этап «lost»: нет шага «nowhere» (from)',
                                    'Этап «early»: версии дерева «nope» в билде нет',
                                    'Этап «early»: kind — род баз из данных игры (str_armour, int_armour, …)',
                                    'Этап «early»: attrs — список атрибутов из данных игры (str, dex, int)',
                                    'Этап «early»: стат «life» записан дважды',
                                    'Этап «early»: stats — список статов (id из таблицы статов данных игры)',
                                    'Этапы билда: у записи нет id'])
        self.assertEqual(plan['stages'], [
            {'id': 'start', 'name': 'Старт', 'tree': 'start', 'kind': 'str_armour', 'attrs': ['str'],
             'stats': [{'id': 'life'}, {'id': 'es', 'cap': 6000}]},
            {'id': 'early', 'from': 'clearfell', 'stats': [{'id': 'life'}]},
            {'id': 'late', 'from': 'redvale', 'tree': 'minions', 'kind': 'int_armour', 'attrs': []}])
        # этапов нет — нет и списка; первому этапу шаг начала не нужен
        self.assertEqual(core.norm_plan(ROUTE)[0]['stages'], [])
        self.assertEqual(core.norm_plan(dict(ROUTE, stages=[{'id': 'a', 'from': 'redvale'}]))[1],
                         ['Этап «a»: первый этап действует с самого начала — шаг начала (from) ему не нужен'])
        # прежние разделы билда больше не читаются: о них сказано, а не молча пропущено
        self.assertEqual(core.norm_plan(dict(ROUTE, stats=[{'id': 'life'}], defence=[]))[1],
                         ['Раздел stats больше не читается: статы — параметр этапа билда (stages)',
                          'Раздел defence больше не читается: база защиты — параметр этапа билда (stages)'])

    def test_stage_names_only_what_it_changes(self):
        """Этап называет только то, что на нём меняется: остальное действует как на прежнем."""
        plan = core.norm_plan(dict(TREE, stages=[
            {'id': 'start', 'name': 'Старт', 'tree': 'start', 'kind': 'str_armour', 'attrs': ['str'], 'stats': ['life']},
            {'id': 'mid', 'from': 'clearfell', 'name': 'Середина', 'stats': ['es', 'life']},
            {'id': 'late', 'from': 'redvale', 'name': 'Конец', 'tree': 'minions', 'attrs': []}]))[0]
        self.assertEqual(core.buildstage.per_step(plan), [0, 1, 1, 2, 2, 2, 2, 2][:len(plan['steps'])])
        got = [core.buildstage.at(plan, pos) for pos in (None, 0, 1, 3)]
        self.assertEqual([(g['id'], g['tree'], g['kind'], g['attrs'], [s['id'] for s in g['stats']], g['own']) for g in got], [
            ('start', 'start', 'str_armour', ['str'], ['life'], ['tree', 'kind', 'attrs', 'stats']),
            ('start', 'start', 'str_armour', ['str'], ['life'], ['tree', 'kind', 'attrs', 'stats']),
            ('mid', 'start', 'str_armour', ['str'], ['es', 'life'], ['stats']),
            ('late', 'minions', 'str_armour', [], ['es', 'life'], ['tree', 'attrs'])])
        # кто назвал действующее: дерево и атрибуты — сам этап, базу — первый, статы — второй
        self.assertEqual(got[3]['by'], {'tree': 2, 'kind': 0, 'attrs': 2, 'stats': 1})
        self.assertEqual(core.buildstage.version(plan, 'tree', 3)['id'], 'minions')
        self.assertEqual(core.buildstage.users(plan, 'tree'), {'start': ['Старт'], 'minions': ['Конец']})
        self.assertIsNone(core.buildstage.at(core.norm_plan(ROUTE)[0], 0))

    def test_tree_plan_is_checked(self):
        bad = dict(ROUTE, tree={'phases': [
            {'id': 'a', 'nodes': [{'id': 'x', 'name': 'Икс'}, {'id': 'x', 'name': 'Икс'}]},
            {'id': 'b', 'from': 'nowhere', 'nodes': []}]})
        plan, problems = core.norm_plan(bad)
        self.assertEqual(problems, ['Дерево, версия «a»: узел «x» записан дважды',
                                    'Дерево, версия «b»: поле from больше не читается — с какого шага версия '
                                    'действует, говорит этап билда (stages)'])
        self.assertEqual([n['id'] for n in plan['tree']['phases'][0]['nodes']], ['x'])
        # без плана дерева страница ничего о дереве не показывает
        self.assertIsNone(build(RUN_LINES, plan=ROUTE)[1]['tree'])
        # версии есть, но ни один этап их не назвал: плана на шаге нет
        t = build(RUN_LINES, plan=dict(TREE, stages=[]))[1]['tree']
        self.assertEqual((t['now'], t['phase'], t['total'], t['next']), (None, None, 0, []))
        self.assertNotIn('versions', t)


class DeriveTest(unittest.TestCase):
    def test_current_zone_and_hero(self):
        _, view, _ = build(RUN_LINES)
        self.assertEqual(view['zone']['name'], 'Грельвуд')
        self.assertEqual(view['zone']['level'], 4)
        self.assertFalse(view['zone']['town'])
        self.assertEqual(view['hero']['level'], 3)
        self.assertEqual(view['step']['id'], 'grelwood')
        self.assertEqual(view['step']['next'], 'Мрачные заросли')
        self.assertTrue(view['onStep'])
        self.assertEqual([r['state'] for r in view['route']], ['behind', 'behind', 'current', 'ahead'])

    def test_overdue_after_leaving_step(self):
        _, view, _ = build(RUN_LINES)
        self.assertEqual(goal(view, 'weapon-crossbow')['urgency'], 'overdue')
        self.assertEqual(goal(view, 'skill-bomb')['urgency'], 'overdue')
        self.assertEqual(sorted(g['id'] for g in view['overdue']), ['skill-bomb', 'weapon-crossbow'])

    def test_soft_goal_never_turns_red(self):
        _, view, _ = build(RUN_LINES)
        self.assertEqual(goal(view, 'helmet-any')['urgency'], 'due')

    def test_due_on_current_step_and_seek_ahead(self):
        _, view, _ = build(RUN_LINES)
        self.assertEqual(goal(view, 'amulet-1')['urgency'], 'due')
        _, early, _ = build(upto(RUN_LINES, gen('20:20:18', 15, 'G1_town')))
        self.assertEqual(early['zone']['name'], 'Клирфелл')
        self.assertEqual(goal(early, 'weapon-crossbow')['urgency'], 'due')
        self.assertEqual(goal(early, 'amulet-1')['urgency'], 'seek')
        self.assertEqual(early['overdue'], [])

    def test_town_keeps_step_of_the_zone_we_came_from(self):
        _, view, _ = build(upto(RUN_LINES, gen('20:33:10', 2, 'G1_2')))
        self.assertTrue(view['zone']['town'])
        self.assertEqual(view['step']['id'], 'clearfell')
        # ни списка «в городе», ни задач (строк текста) у шага нет: всё, что на шаге делают, — его цели; задачи из
        # плана, записанного раньше, не читаются
        self.assertEqual(('notes' in view['step'], 'town' in view['step']), (False, False))
        self.assertEqual([g['id'] for g in view['step']['goals']], ['weapon-crossbow', 'skill-bomb'])

    def test_act_labels(self):
        self.assertEqual(core.act_of('G1_13_2'), 'Акт 1')
        self.assertEqual(core.act_of('G2_10_1'), 'Акт 2')
        self.assertEqual(core.act_of('P3_1'), 'Интерлюдия 3')
        self.assertEqual(core.act_of('Sanctum_1_Foyer_1'), 'Прочее')
        self.assertEqual(core.act_of(None), 'Прочее')
        _, view, _ = build(RUN_LINES)
        self.assertEqual({c['act'] for c in view['cards']}, {'Акт 1'})

    def test_route_section_opens_only_forward(self):
        # Раздел маршрута открывает только шаг вперёд по сюжету — первый шаг в зоне акта, до которого маршрут ещё не
        # доходил. Вернуться в пройденную зону герой может откуда угодно: шаг-возврат стоит в разделе, где его
        # поставил автор. Их слова: «восхождения не должны создавать обёртку актом… первые мы можем не брать изнутри
        # этого акта, а взять на третьем», «обезьяну пропускать, но потом в 4 акте вернуться добрать», «возврат к
        # колодцу душ» с карт.
        def acts(*specs):
            steps = [dict({'id': 's%d' % n}, **(x if isinstance(x, dict) else {'zone': x})) for n, x in enumerate(specs)]
            return [str(a) for a in core.step_acts(steps)]
        # обычный ход: акты по номерам, интерлюдии — в любом порядке, карты; шаг по событию — в разделе шага перед ним
        self.assertEqual(acts('G1_1', 'G2_1', {'event': 'ascend'}, 'G3_1', 'G4_1', 'P3_1', 'P1_1', 'G_Endgame_Town', {'level': 65}),
                         ['Акт 1', 'Акт 2', 'Акт 2', 'Акт 3', 'Акт 4', 'Интерлюдия 3', 'Интерлюдия 1', 'Карты', 'Карты'])
        # возврат раздела не открывает: испытание Сехем (зона второго акта), взятое в третьем акте, и пропущенный
        # босс третьего акта, за которым вернулись из четвёртого
        self.assertEqual(acts('G1_1', 'G2_1', 'G3_1', 'G2_13', {'event': 'ascend'}, 'G3_2', 'G4_1', 'G3_2_2', 'G4_2'),
                         ['Акт 1', 'Акт 2', 'Акт 3', 'Акт 3', 'Акт 3', 'Акт 3', 'Акт 4', 'Акт 4', 'Акт 4'])
        # третье восхождение среди этапов карт: и оно, и этапы карт за ним остаются на картах — так же возврат в зону
        # первого акта
        self.assertEqual(acts('G2_13', 'P1_1', 'G_Endgame_Town', {'level': 65}, 'G2_13', {'event': 'ascend3'}, {'level': 70},
                              'G1_4', {'level': 79}),
                         ['Акт 2', 'Интерлюдия 1', 'Карты', 'Карты', 'Карты', 'Карты', 'Карты', 'Карты', 'Карты'])
        # раздел открывается один раз: вернулись из второй интерлюдии в первую — возврат, а не первая заново
        self.assertEqual(acts('P1_1', 'P2_1', 'P1_2', 'P3_1'), ['Интерлюдия 1', 'Интерлюдия 2', 'Интерлюдия 2', 'Интерлюдия 3'])
        # план только для карт: акта в маршруте не было, но сюжет уже дальше — зона кампании раздела не открывает
        self.assertEqual(acts('G_Endgame_Town', 'G2_13', {'level': 65}), ['Карты', 'Карты', 'Карты'])
        # зона без места в сюжете (комната испытания, узел механики) раздела не открывает; до первого раздела — «Прочее»
        self.assertEqual(acts({'event': 'x'}, 'Sanctum_1_Foyer_1', 'G1_1', 'Sanctum_1_Foyer_1', 'ChayulaLeague'),
                         ['Прочее', 'Прочее', 'Акт 1', 'Акт 1', 'Акт 1'])
        # этап карт (шаг по уровню зоны) на картах сам — и без шага убежища перед ним
        self.assertEqual(acts('P1_1', {'level': 65}, {'level': 70}), ['Интерлюдия 1', 'Карты', 'Карты'])
        self.assertEqual(core.step_acts(None), [])
        self.assertEqual((core.act_rank('G2_10_1'), core.act_rank('P3_1'), core.act_rank('MapCrypt'),
                          core.act_rank('G_Endgame_Town'), core.act_rank('Sanctum_1_Foyer_1'), core.act_rank(None)),
                         (2, core.RANK_INTERLUDE, core.RANK_MAPS, core.RANK_MAPS, None, None))

    def test_trial_among_map_stages_stays_on_maps(self):
        # Их план: третье восхождение (зона второго акта) стоит после «Карты 1–5». Страница на этом шаге и на этапах
        # карт за ним — на картах: акт текущего шага «Карты» (по нему строка опыта говорит тирами карт), карточки
        # шагов — в разделе «Карты». Цели времени у «Карт» нет: у этапов карт её нет, и 30 минут испытания — не цель
        # пройти карты; своя цель шага испытания остаётся.
        steps = [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
                 {'id': 'trial', 'zone': 'G2_13', 'name': 'Испытание Сехем', 'target': '20:00'},
                 {'id': 'maps', 'zone': 'G_Endgame_Town', 'name': 'Выход на карты'},
                 {'id': 'maps-65', 'level': 65, 'name': 'Карты 1–5'},
                 {'id': 'trial-3', 'zone': 'G2_13', 'name': 'Третье восхождение', 'target': '28:00'},
                 {'id': 'after-3', 'event': 'ascend3', 'name': 'После третьего восхождения', 'target': '2:00'},
                 {'id': 'maps-70', 'level': 70, 'name': 'Карты 6–10'}]
        plan = dict(PLAN, steps=steps, goals=[], stages=[{'id': 'start', 'name': 'Кампания'},
                                                          {'id': 'late', 'from': 'maps', 'name': 'Карты'}])
        lines = (zone('20:00:00', 1, 'G1_1', 'Берег реки') + zone('20:10:00', 22, 'G2_13', 'Испытание Сехем')
                 + zone('20:30:00', 65, 'G_Endgame_Town', 'Убежище в зиккурате') + zone('20:40:00', 66, 'MapAugury', 'Карта')
                 + zone('22:00:00', 60, 'G2_13', 'Испытание Сехем', 2))
        _, view, problems = build(lines, plan=plan)
        self.assertEqual((problems, view['step']['id'], view['act']), ([], 'trial-3', 'Карты'))
        self.assertEqual([str(c['act']) for c in view['cards']], ['Акт 1', 'Акт 2', 'Карты', 'Карты', 'Карты', 'Карты', 'Карты'])
        t = view['time']
        self.assertEqual((t['step']['target'], str(t['act']['name']), t['act']['target'], t['act']['steps'],
                          str(t['stretch']['name']), t['stretch']['target']), (1680, 'Карты', None, 5, 'Карты', None))
        self.assertEqual([(str(a['name']), a['steps'], a['target']) for a in view['acts']],
                         [('Акт 1', 1, None), ('Акт 2', 1, 1200), ('Карты', 5, None)])
        # первая карта 70-го уровня после испытания: этап «Карты 6–10» — тоже «Карты»
        _, view, _ = build(lines + zone('22:40:00', 70, 'MapCrypt', 'Карта', 3) + zone('22:50:00', 70, 'MapMire', 'Карта', 4), plan=plan)
        self.assertEqual((view['step']['id'], view['act'], str(view['time']['act']['name']), view['time']['act']['target']),
                         ('maps-70', 'Карты', 'Карты', None))

    def test_map_stage_lasts_through_a_step_between_stages(self):
        # Этап карт длится, пока не откроется следующий, — и через шаг, поставленный между этапами. Попытка третьего
        # испытания не удалась (или восхождение взято), герой снова на карте младшего тира: это карта этапа «Карты 1–5»,
        # а не уход с маршрута. Страница остаётся на шаге испытания (он впереди дел), его цель не «позади», а время
        # идёт этапу карт. Карта 70-го уровня открывает следующий этап, как и раньше.
        steps = [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
                 {'id': 'trial', 'zone': 'G2_13', 'name': 'Испытание Сехем'},
                 {'id': 'maps', 'zone': 'G_Endgame_Town', 'name': 'Выход на карты'},
                 {'id': 'maps-65', 'level': 65, 'name': 'Карты 1–5'},
                 {'id': 'trial-3', 'zone': 'G2_13', 'name': 'Третье восхождение', 'target': '28:00'},
                 {'id': 'after-3', 'event': 'ascend3', 'name': 'После третьего восхождения'},
                 {'id': 'maps-70', 'level': 70, 'name': 'Карты 6–10'}]
        goals = [{'id': 'asc', 'title': 'Третье восхождение', 'need': 'trial-3'}]
        plan = dict(PLAN, steps=steps, goals=goals)
        self.assertEqual([core.map_stage(steps, i) for i in (None, 0, 2, 3, 4, 5, 6, 99)], [None, None, None, 3, 3, 3, 6, 6])
        self.assertIsNone(core.map_stage([], 0))
        base = (zone('20:00:00', 1, 'G1_1', 'Берег реки') + zone('20:10:00', 22, 'G2_13', 'Испытание Сехем')
                + [ascend('20:15:00', 'AscendancySorceress3Small1'), ascend('20:15:05', 'AscendancySorceress3Small2')]
                + zone('20:30:00', 65, 'G_Endgame_Town', 'Убежище') + zone('20:40:00', 66, 'MapAugury', 'Карта')
                + zone('22:00:00', 60, 'G2_13', 'Испытание Сехем', 2))
        # попытка не удалась: убежище и карта третьего тира
        failed = base + zone('22:20:00', 65, 'G_Endgame_Town', 'Убежище') + zone('22:21:00', 67, 'MapCrypt', 'Карта', 3)
        _, view, problems = build(failed + [lvl('22:31:00', 2)], plan=plan)
        self.assertEqual((problems, view['step']['id'], view['onStep'], view['beyond']), ([], 'trial-3', False, False))
        self.assertEqual((view['time']['step']['busy'], view['time']['step']['live'], view['time']['out']), ('Карты 1–5', False, False))
        self.assertEqual(goal(view, 'asc')['urgency'], 'due')        # шаг не пройден: цель не опаздывает
        cards = {c['id']: c for c in view['cards']}
        # время: до испытания 80 минут карты, 20 минут испытание и минута убежища после него, потом снова карта этапа
        self.assertEqual((cards['maps-65']['took'], cards['trial-3']['took'], cards['trial-3']['offTime']), (5400, 1260, 0))
        # восхождение взято, герой на карте младшего тира: страница на шаге «После третьего восхождения», время — этапу карт
        done = base + [ascend('22:20:0%d' % k, 'AscendancySorceress3Small%d' % k) for k in (3, 4, 5, 6)]
        low = done + zone('22:25:00', 65, 'G_Endgame_Town', 'Убежище') + zone('22:30:00', 67, 'MapCrypt', 'Карта', 3)
        _, view, _ = build(low + [lvl('22:40:00', 2)], plan=plan)
        self.assertEqual((view['step']['id'], view['onStep'], view['beyond'], view['time']['step']['busy']),
                         ('after-3', False, False, 'Карты 1–5'))
        # карта 70-го уровня — следующий этап
        _, view, _ = build(low + zone('22:50:00', 70, 'MapMire', 'Карта', 4), plan=plan)
        self.assertEqual((view['step']['id'], view['onStep'], view['beyond']), ('maps-70', True, False))
        # без этапов карт позади правило прежнее: карта после шага-города «Выход на карты» — шаг позади
        hub = dict(plan, steps=steps[:3], goals=[])
        _, view, _ = build(base[:-3] + zone('20:50:00', 66, 'MapCrypt', 'Карта', 5), plan=hub)
        self.assertEqual((view['step']['id'], view['onStep'], view['beyond']), ('maps', False, True))

    def test_cards_for_every_step(self):
        _, view, _ = build(RUN_LINES, [('weapon-crossbow', 2)])
        cards = view['cards']
        self.assertEqual([c['id'] for c in cards], ['riverbank', 'clearfell', 'grelwood', 'tangle'])
        self.assertEqual([c['state'] for c in cards], ['behind', 'behind', 'current', 'ahead'])
        self.assertNotIn('notes', cards[1])
        self.assertEqual([g['urgency'] for g in cards[1]['goals']], ['done', 'overdue'])
        self.assertEqual(view['step']['id'], cards[2]['id'])
        # что дальше, страница берёт из следующей карточки: она в том же списке, по порядку маршрута
        self.assertEqual((view['pos'], cards[view['pos'] + 1]['name']), (2, cards[3]['name']))

    def test_skills_follow_the_route_and_supports_sit_with_their_skill(self):
        steps = PLAN['steps']
        plan = dict(PLAN, goals=[
            # в плане цели записаны вперемешку, как это бывает при дописывании
            {'id': 'sup-2', 'group': 'Навыки', 'title': 'Залповый огонь', 'for': 'flash', 'need': 'tangle'},
            {'id': 'flash', 'group': 'Навыки', 'title': 'Ослепляющая граната', 'need': 'grelwood'},
            {'id': 'sup-1', 'group': 'Навыки', 'title': 'Залповый огонь', 'for': 'fire', 'need': 'grelwood'},
            {'id': 'later', 'group': 'Навыки', 'title': 'Без срока'},
            {'id': 'fire', 'group': 'Навыки', 'title': 'Взрывная граната', 'need': 'clearfell'},
            {'id': 'bomb', 'group': 'Навыки', 'title': 'Морозная бомба', 'need': 'clearfell'},
            {'id': 'lvl', 'group': 'Уровень', 'title': '7 уровень', 'reach': 7, 'need': 'tangle'},
            {'id': 'orphan', 'group': 'Уровень', 'title': 'Чужой', 'for': 'fire'},
        ])
        _, view, problems = build(upto(RUN_LINES, gen('20:20:18', 15, 'G1_town')), plan=plan)
        self.assertEqual(problems, [])
        skills = view['groups'][0]
        self.assertEqual(skills['name'], 'Навыки')
        # умения по шагам маршрута, при равном шаге — как в плане; без срока — в конце
        self.assertEqual([g['id'] for g in skills['goals']], ['fire', 'bomb', 'flash', 'later'])
        self.assertEqual([[c['id'] for c in g['children']] for g in skills['goals']], [['sup-1'], [], ['sup-2'], []])
        self.assertEqual(goal(view, 'sup-2')['fullTitle'], 'Залповый огонь → Ослепляющая граната')
        self.assertEqual(goal(view, 'fire')['fullTitle'], 'Взрывная граната')
        # камень из другой группы остаётся в своей, но называет умение
        other = view['groups'][1]
        self.assertEqual([g['id'] for g in other['goals']], ['orphan', 'lvl'][::-1])
        self.assertEqual(goal(view, 'orphan')['fullTitle'], 'Чужой → Взрывная граната')
        # среди целей шага цель подписана полностью: камень поддержки называет своё умение
        self.assertEqual([(g['id'], g['fullTitle']) for g in view['cards'][2]['goals']],
                         [('flash', 'Ослепляющая граната'), ('sup-1', 'Залповый огонь → Взрывная граната')])

    def test_goals_of_a_step_are_those_due_on_it(self):
        """Что закрыть на шаге, говорит срок самой цели: отдельных списков («проверок») у шага нет. Босс — своим
        блоком; «любая вещь в слоте» — на плитке слота, а не среди целей шага. Список проверок из файла,
        записанного раньше, не читается вовсе — даже с целью, которой нет."""
        steps = [dict(s) for s in PLAN['steps']]
        steps[1] = dict(steps[1], gates=[{'title': 'Перед боссом', 'goals': ['weapon-sceptre', 'nope']}])
        goals = PLAN['goals'] + [{'id': 'boss-x', 'kind': 'boss', 'title': 'Страж', 'need': 'clearfell'}]
        plan, problems = core.norm_plan(dict(PLAN, steps=steps, goals=goals))
        self.assertEqual(problems, [])
        _, view, _ = build(upto(RUN_LINES, gen('20:33:10', 2, 'G1_2')), plan=dict(PLAN, steps=steps, goals=goals))
        self.assertEqual(view['step']['id'], 'clearfell')
        # срок на шаге у арбалета, шлема («любой») и бомбы: шлем — не цель шага
        self.assertEqual([g['id'] for g in view['step']['goals']], ['weapon-crossbow', 'skill-bomb'])
        self.assertEqual([g['id'] for g in view['step']['bosses']], ['boss-x'])
        self.assertNotIn('gates', view['step'])
        # у каждого шага — свои: на шаге без сроков целей нет
        self.assertEqual([[g['id'] for g in c['goals']] for c in view['cards']],
                         [[], ['weapon-crossbow', 'skill-bomb'], ['amulet-1'], ['weapon-sceptre', 'amulet-2']])

    def test_marks_close_goals(self):
        _, view, _ = build(RUN_LINES, [('weapon-crossbow', 2), ('skill-bomb', 2), ('helmet-any', 2)])
        self.assertEqual(view['overdue'], [])
        weapon = view['slots'][0]
        self.assertEqual(weapon['worn']['id'], 'weapon-crossbow')
        self.assertEqual(weapon['next']['id'], 'weapon-sceptre')
        # отметка рукой: нажатие на неё же её снимает (status есть, locked нет)
        self.assertEqual((weapon['worn']['status'], weapon['worn']['locked']), (2, False))
        helmet = view['slots'][1]
        self.assertEqual(helmet['worn']['id'], 'helmet-any')
        self.assertIsNone(helmet['next'])

    def test_unmark_returns_goal(self):
        _, view, _ = build(RUN_LINES, [('weapon-crossbow', 2), ('weapon-crossbow', 0)])
        self.assertEqual(goal(view, 'weapon-crossbow')['urgency'], 'overdue')
        self.assertIsNone(view['slots'][0]['worn'])

    def test_bag_mark_of_an_old_run_means_nothing(self):
        # Рюкзака нет: отметка «в рюкзаке» (статус 1), оставшаяся от прежних забегов, вещь слота не закрывает —
        # вещь либо надета, либо нет
        _, view, _ = build(RUN_LINES, [('amulet-2', 1)])
        amulet = view['slots'][2]
        self.assertEqual((amulet['worn'], amulet['bag'], amulet['next']['id']), (None, None, 'amulet-1'))
        self.assertEqual(amulet['chain'], ['amulet-1', 'amulet-2'])
        # надетая (статус 2) — закрывает и ступени под собой
        _, view, _ = build(RUN_LINES, [('amulet-2', 2)])
        self.assertEqual((view['slots'][2]['worn']['id'], view['slots'][2]['next']), ('amulet-2', None))

    def test_close_on_equip_keeps_earlier_goal_alive(self):
        _, view, _ = build(RUN_LINES, [('weapon-sceptre', 1)])
        self.assertEqual(view['slots'][0]['next']['id'], 'weapon-crossbow')
        _, view, _ = build(RUN_LINES, [('weapon-sceptre', 2)])
        self.assertEqual(view['slots'][0]['worn']['id'], 'weapon-sceptre')
        self.assertIsNone(view['slots'][0]['next'])
        self.assertEqual(view['overdue'][0]['id'], 'skill-bomb')

    def test_stash_slot_goal_is_done_when_found(self):
        # Скипетр копят до вознесения: нашёл — цель закрыта, слот сразу показывает, что искать дальше.
        plan = dict(PLAN)
        plan['slots'] = PLAN['slots'] + [{'id': 'sceptre', 'name': 'Скипетр', 'doneOn': 'find'}]
        plan['goals'] = PLAN['goals'] + [
            {'id': 'sc-any', 'slot': 'sceptre', 'title': 'Скипетр', 'need': 'tangle'},
            {'id': 'sc-spirit', 'slot': 'sceptre', 'title': 'Скипетр: префикс духа', 'need': 'tangle'},
            {'id': 'sc-minion', 'slot': 'sceptre', 'title': 'Скипетр: суффикс приспешников', 'need': 'tangle'},
        ]
        _, view, problems = build(RUN_LINES, [('sc-any', 1)], plan=plan)
        self.assertEqual(problems, [])
        slot = view['slots'][3]
        self.assertEqual((slot['worn']['id'], slot['worn']['urgency'], slot['worn']['find']), ('sc-any', 'done', True))
        self.assertEqual(slot['next']['id'], 'sc-spirit')
        due = [g for g in view['cards'][3]['goals'] if g['id'].startswith('sc-')]
        self.assertEqual([(g['id'], g['urgency'] == 'done') for g in due],
                         [('sc-any', True), ('sc-spirit', False), ('sc-minion', False)])
        # рюкзака нет: отметку «найдено» журнал так и называет, без места
        self.assertEqual(view['history'][0]['text'], 'Скипетр: Скипетр — найдено')
        # Найден лучший: промежуточная цель закрыта, искать больше нечего.
        _, view, _ = build(RUN_LINES, [('sc-any', 1), ('sc-minion', 1)], plan=plan)
        slot = view['slots'][3]
        self.assertEqual(slot['worn']['id'], 'sc-minion')
        self.assertIsNone(slot['next'])
        # В обычном слоте находка цель не закрывает: вещь ещё надо надеть (а «в рюкзаке» больше не бывает).
        _, view, _ = build(RUN_LINES, [('weapon-crossbow', 1)], plan=plan)
        self.assertEqual((view['slots'][0]['worn'], view['slots'][0]['bag'], view['slots'][0]['next']['id']),
                         (None, None, 'weapon-crossbow'))
        # Цель может переопределить слот; неизвестное значение — замечание к плану.
        plan['goals'] = plan['goals'][:-1] + [dict(plan['goals'][-1], doneOn='equip')]
        _, view, _ = build(RUN_LINES, [('sc-minion', 1)], plan=plan)
        self.assertEqual((view['slots'][3]['bag'], view['slots'][3]['worn']), (None, None))
        plan['slots'] = PLAN['slots'] + [{'id': 'sceptre', 'name': 'Скипетр', 'doneOn': 'bag'}]
        _, _, problems = build(RUN_LINES, plan=plan)
        self.assertEqual(problems, ['«sceptre»: doneOn бывает только find или equip'])

    def test_history_is_newest_first(self):
        _, view, _ = build(RUN_LINES, [('weapon-crossbow', 2)])
        self.assertEqual(view['history'][0]['text'], 'Оружие: Арбалет — надето')
        self.assertEqual(view['history'][1]['text'], 'Грельвуд · зона 4')
        texts = [h['text'] for h in view['history']]
        self.assertIn('Награда: +10% к сопротивлению холоду', texts)
        self.assertIn('Фильтр: base1', texts)

    def test_plan_problems_are_reported(self):
        plan, problems = core.norm_plan({
            'slots': [{'id': 'weapon'}],
            'steps': [{'id': 'a', 'filter': 'ghost'}],
            'goals': [{'id': 'g', 'slot': 'hat', 'need': 'zzz'}],
            'filters': {'ghost': {'name': '', 'inGame': False}},       # фильтра шага в игре нет (так говорит сервер)
        })
        self.assertEqual(len(problems), 3)
        self.assertIn('Шаг «a»: фильтра «ghost» нет в игре', problems)

    def test_empty_run_does_not_break(self):
        plan, _ = core.norm_plan(PLAN)
        view = core.derive(plan, core.Run(), 0)
        self.assertIsNone(view['zone'])
        self.assertIsNone(view['step'])
        self.assertIsNone(view['pos'])
        self.assertEqual(view['hero']['level'], 1)
        self.assertIsNone(view['filter']['id'])


class RouteTest(unittest.TestCase):
    """Порядок шагов, повторные заходы в зону, условие по уровню, фильтр."""

    def step_after(self, lines):
        _, view, _ = build(lines, plan=ROUTE)
        return view['step']['id'] if view['step'] else None

    def test_peek_into_next_zone_stays_on_step(self):
        full = RUN_LINES + RUN_TAIL
        self.assertEqual(self.step_after(upto(full, gen('20:40:45', 4, 'G1_4'))), 'grelwood-1')
        self.assertEqual(self.step_after(upto(full, gen('20:49:14', 5, 'G1_5'))), 'grelwood-1')

    def test_same_zone_twice_in_route(self):
        full = RUN_LINES + RUN_TAIL
        self.assertEqual(self.step_after(upto(full, gen('21:13:41', 15, 'G1_town'))), 'redvale')
        self.assertEqual(self.step_after(upto(full, gen('21:20:41', 6, 'G1_6', 9))), 'grelwood-2')
        _, view, _ = build(full, plan=ROUTE)
        self.assertEqual(view['step']['id'], 'tangle')
        self.assertEqual(view['step']['next'], 'Кладбище Вечных')
        self.assertEqual([r['state'] for r in view['route']],
                         ['behind', 'behind', 'behind', 'behind', 'behind', 'current', 'ahead', 'ahead'])

    def test_revisit_step_comes_only_as_the_next_step(self):
        """Шаг повторного захода (его зона уже была у шага раньше) наступает только следующим: заход в его зону с
        дальнего шага — ради прежней цели (ещё одна попытка испытания Сехем), а не прыжок мимо шагов между ними."""
        plan = {'steps': [{'id': 'trial', 'zone': 'G2_13', 'name': 'Испытание Сехем'},
                          {'id': 'a', 'zone': 'G3_1', 'name': 'А'}, {'id': 'b', 'zone': 'G3_3', 'name': 'Б'},
                          {'id': 'trial-3', 'zone': 'G2_13', 'name': 'Испытание Сехем · третье'}], 'goals': []}
        lines = (zone('20:00:00', 22, 'G2_13', 'Испытание Сехем') + zone('20:10:00', 33, 'G3_1', 'Болото')
                 + zone('20:20:00', 22, 'G2_13', 'Испытание Сехем') + zone('20:40:00', 33, 'G3_1', 'Болото'))
        _, view, _ = build(lines, plan=plan)
        self.assertEqual(view['step']['id'], 'a')          # двадцать минут в испытании с шага «А» — шаг прежний
        lines += zone('20:50:00', 34, 'G3_3', 'Джунгли') + zone('21:00:00', 22, 'G2_13', 'Испытание Сехем')
        _, view, _ = build(lines, plan=plan)
        self.assertEqual(view['step']['id'], 'trial-3')    # с шага прямо перед ним — обычный переход

    def test_far_milestone_is_not_shown_as_next_step(self):
        lines = RUN_LINES + RUN_TAIL + zone('21:39:18', 7, 'G1_7', 'Кладбище Вечных')
        _, view, _ = build(lines, plan=ROUTE)
        self.assertEqual(view['step']['id'], 'cemetery')
        self.assertIsNone(view['step']['next'])
        self.assertTrue(view['route'][7]['far'])
        self.assertEqual(goal(view, 'gold')['urgency'], 'seek')
        _, view, _ = build(lines + zone('23:00:00', 22, 'G2_13', 'Испытание Сехем'), plan=ROUTE)
        self.assertEqual(view['step']['id'], 'ascension')
        self.assertEqual(goal(view, 'gold')['urgency'], 'due')

    def test_unknown_zone_puts_whole_plan_behind(self):
        _, view, _ = build(RUN_LINES + RUN_TAIL + zone('21:40:00', 3, 'G1_3', 'Грязевая нора'), plan=ROUTE)
        self.assertTrue(view['beyond'])
        self.assertFalse(view['onStep'])
        self.assertEqual(view['step']['id'], 'tangle')
        self.assertEqual(view['route'][5]['state'], 'behind')
        self.assertEqual(goal(view, 'gold')['urgency'], 'seek')

    def test_returning_to_earlier_zone_keeps_position(self):
        _, view, _ = build(RUN_LINES + RUN_TAIL + zone('21:40:00', 2, 'G1_2', 'Клирфелл'), plan=ROUTE)
        self.assertEqual(view['step']['id'], 'tangle')
        self.assertFalse(view['beyond'])
        self.assertFalse(view['onStep'])
        self.assertEqual(view['route'][5]['state'], 'current')

    def test_hero_level_gate(self):
        full = RUN_LINES + RUN_TAIL
        _, view, _ = build(full, plan=ROUTE)
        flash = goal(view, 'skill-flash')
        self.assertEqual(flash['urgency'], 'early')
        self.assertEqual(flash['heroLevel'], 6)
        self.assertEqual(view['ready'], [])
        _, view, _ = build(full + [lvl('21:35:00', 6)], plan=ROUTE)
        self.assertEqual(goal(view, 'skill-flash')['urgency'], 'due')
        self.assertEqual([g['id'] for g in view['ready']], ['skill-flash'])
        later = full + [lvl('21:35:00', 6)] + zone('21:50:00', 7, 'G1_7', 'Кладбище Вечных')
        _, view, _ = build(later, plan=ROUTE)
        self.assertEqual(goal(view, 'skill-flash')['urgency'], 'overdue')
        self.assertEqual(view['ready'], [])
        _, view, _ = build(later, [('skill-flash', 2)], plan=ROUTE)
        self.assertEqual(goal(view, 'skill-flash')['urgency'], 'done')

    def test_filter_tracking(self):
        full = RUN_LINES + RUN_TAIL
        _, view, _ = build(upto(full, flt('21:01:42', 'simple1')), plan=ROUTE)
        self.assertEqual(view['filter']['id'], 'base1')
        self.assertEqual(view['filter']['name'], 'Базовый')
        self.assertEqual(view['filter']['expected'], 'simple1')
        self.assertIs(view['filter']['match'], False)
        _, view, _ = build(full, plan=ROUTE)
        self.assertEqual(view['filter']['name'], 'Простой')
        self.assertNotIn('note', view['filter'])          # заметок о фильтрах больше нет: название — из самой игры
        self.assertIs(view['filter']['match'], True)
        _, view, _ = build(upto(full, gen('20:49:14', 5, 'G1_5')), plan=ROUTE)
        self.assertIsNone(view['filter']['expected'])
        self.assertIsNone(view['filter']['match'])

    def test_step_shows_its_filter(self):
        full = RUN_LINES + RUN_TAIL
        # на Грельвуде фильтр ещё не назначен
        _, view, _ = build(upto(full, gen('20:49:14', 5, 'G1_5')), plan=ROUTE)
        self.assertIsNone(view['step']['filter'])
        # вошли в Красную Долину со старым фильтром: шаг просит включить новый
        _, view, _ = build(upto(full, flt('21:01:42', 'simple1')), plan=ROUTE)
        self.assertEqual(view['step']['filter'], {'id': 'simple1', 'name': 'Простой', 'none': False, 'loaded': False, 'switch': True,
                                                  'missing': False})
        # фильтр загружен; на следующих шагах он тот же, смены нет
        _, view, _ = build(full, plan=ROUTE)
        self.assertEqual(view['step']['filter'], {'id': 'simple1', 'name': 'Простой', 'none': False, 'loaded': True, 'switch': False,
                                                  'missing': False})

    def test_filter_missing_from_the_game(self):
        """Фильтр шага есть в плане, а в игре его нет (игрок плана на него не подписан): строка фильтра и карточка шага
        говорят «нет в игре», а у кода фильтра с сайта есть страница — на ней подписываются."""
        full = RUN_LINES + RUN_TAIL
        plan = dict(ROUTE, filters=dict(ROUTE['filters'], simple1=dict(ROUTE['filters']['simple1'], inGame=False)))
        _, view, problems = build(upto(full, flt('21:01:42', 'simple1')), plan=plan)
        self.assertTrue(view['filter']['expectedMissing'])
        self.assertFalse(view['filter']['expectedPage'])          # «simple1» — не код фильтра с сайта
        self.assertTrue(view['step']['filter']['missing'])
        self.assertIn('Шаг «Красная Долина»: фильтра «Простой» нет в игре', problems)
        site = 'Ab3dE6gH'
        steps = [dict(s, filter=site) if s.get('filter') == 'simple1' else s for s in ROUTE['steps']]
        plan = dict(ROUTE, steps=steps, filters=dict(ROUTE['filters'], **{site: {'name': 'Сайт', 'inGame': False}}))
        _, view, _ = build(upto(full, flt('21:01:42', 'simple1')), plan=plan)
        self.assertTrue(view['filter']['expectedMissing'] and view['filter']['expectedPage'])
        self.assertEqual(view['filter']['expectedName'], 'Сайт')
        # списка фильтров аккаунта в логе нет (inGame не известен) — «нет в игре» не говорится
        _, view, _ = build(full, plan=ROUTE)
        self.assertFalse(view['filter']['expectedMissing'])

    def test_pause_stops_the_clock(self):
        """«Пауза» игрока: время героя и шага стоит, пока он не нажмёт «Продолжить» или не зайдёт в боевую зону; город
        паузу не снимает; выход из игры во время паузы не вычитается дважды; список забегов считает так же."""
        plan = core.norm_plan(ROUTE)[0]
        run = core.Run('r', 1000)
        z = lambda ts, code: {'type': 'zone', 'ts': ts, 'code': code, 'level': 2, 'name': code}   # noqa: E731
        run.events = [z(1000, 'G1_1'), z(2000, 'G1_town'), z(5000, 'G1_2')]
        self.assertEqual(core.derive(plan, run, 6000)['run']['active'], 5000)
        # пауза в городе: город её не снимает, снимает вход в боевую зону (G1_2 в 5000)
        run.hold = [{'ts': 2500, 'on': True}]
        v = core.derive(plan, run, 6000)
        self.assertEqual((v['run']['active'], v['run']['held']), (5000 - 2500, False))
        # «Продолжить» раньше — пауза короче; повторная «Пауза» ничего не меняет
        run.hold = [{'ts': 2500, 'on': True}, {'ts': 2600, 'on': True}, {'ts': 3000, 'on': False}]
        self.assertEqual(core.derive(plan, run, 6000)['run']['active'], 5000 - 500)
        # пауза не снята: часы стоят
        run.hold = [{'ts': 5500, 'on': True}]
        v = core.derive(plan, run, 6000)
        self.assertEqual((v['run']['active'], v['run']['held'], v['run']['paused']), (4500, True, True))
        self.assertEqual(core.clean_time(run.events, run.started, 6000, run.hold), 4500)
        # выход из игры во время паузы не вычитается дважды
        run.events = [z(1000, 'G1_1'), {'type': 'leave', 'ts': 2200}, z(2400, 'G1_town'), z(5000, 'G1_2')]
        run.hold = [{'ts': 2100, 'on': True}]
        self.assertEqual(core.derive(plan, run, 6000)['run']['active'], 5000 - 2900)
        self.assertEqual(core.clean_time(run.events, run.started, 6000, run.hold), 5000 - 2900)
        # без пауз — как раньше
        self.assertEqual(core.clean_time(run.events, run.started, 6000), 5000 - 200)

    def test_failed_filter_load_is_said(self):
        """Фильтр не загрузился (Result: false — в нём ошибка): строка фильтра называет его; следующая удачная загрузка
        это снимает."""
        bad = '2026/11/11 21:30:00 1 a [INFO Client 1] [Item Filter] Finished reloading online filter simple1. Result: false. Hash: 0.\n'
        _, view, _ = build(RUN_LINES + RUN_TAIL + [bad], plan=ROUTE)
        self.assertEqual(view['filter']['failed'], 'Простой')
        _, view, _ = build(RUN_LINES + RUN_TAIL + [bad, flt('21:31:00', 'simple1')], plan=ROUTE)
        self.assertIsNone(view['filter']['failed'])

    def test_start_without_filter(self):
        """Старт без фильтра: выключение видно только по настройкам игры, в логе его нет."""
        steps = [dict(s) for s in ROUTE['steps']]
        steps[0]['filter'] = 'none'
        plan, problems = core.norm_plan(dict(ROUTE, steps=steps))
        self.assertEqual(problems, [])
        early = upto(RUN_LINES + RUN_TAIL, gen('20:49:14', 5, 'G1_5'))
        parser, run = core.LogParser(), core.Run()
        for line in early:
            for ev in parser.feed(line):
                if ev['type'] == 'start':
                    run = core.Run(core.run_id(ev['ts']), ev['ts'])
                else:
                    run.events.append(ev)
        # по логу загружен base1, а в настройках фильтр выключен
        view = core.derive(plan, run, 0, None, 'None')
        self.assertTrue(view['filter']['off'])
        self.assertIsNone(view['filter']['id'])
        self.assertIs(view['filter']['match'], True)
        self.assertEqual(view['step']['filter'], {'id': 'none', 'name': 'без фильтра', 'none': True, 'loaded': True, 'switch': False,
                                                  'missing': False})
        # настройки не прочитаны: верим логу, а он говорит, что фильтр включён
        view = core.derive(plan, run, 0)
        self.assertFalse(view['filter']['off'])
        self.assertIs(view['filter']['match'], False)
        self.assertFalse(view['step']['filter']['loaded'])
        # в настройках выбран другой фильтр, чем последний в логе
        view = core.derive(plan, run, 0, None, 'simple1')
        self.assertEqual(view['filter']['name'], 'Простой')
        self.assertIsNone(view['filter']['since'])

    def test_new_filter_version_with_same_id(self):
        def ver(t, fid, h):
            return flt(t, fid).replace('Hash: aa.', 'Hash: %s.' % h)
        lines = RUN_LINES + [ver('22:05:40', 'simple1', 'e51e'), ver('22:05:42', 'base1', 'ce34'),
                             ver('22:05:43', 'simple1', 'e51e'), ver('22:06:28', 'simple1', '0443')]
        _, view, _ = build(lines, plan=ROUTE)
        self.assertEqual(view['filter']['id'], 'simple1')
        self.assertEqual(view['filter']['since'], core.line_ts('2026/11/11 22:06:28 x'))
        texts = [h['text'] for h in view['history']]
        self.assertEqual(texts[0], 'Фильтр обновлён, новая версия: Простой')
        self.assertEqual(texts.count('Фильтр: Простой'), 2)

    def test_manual_move(self):
        _, view, _ = build(RUN_LINES + RUN_TAIL, plan=ROUTE, moves=['redvale'])
        self.assertEqual(view['step']['id'], 'redvale')
        self.assertEqual(view['history'][0]['text'], 'Шаг выбран вручную: Красная Долина')
        _, view, _ = build(RUN_LINES + RUN_TAIL, plan=ROUTE, moves=['nope'])
        self.assertEqual(view['step']['id'], 'tangle')

    def test_peek_into_later_zone_then_back_to_skipped_step(self):
        """Как в настоящем забеге: на 19 секунд зашли в гробницу, потом пошли в мавзолей."""
        plan = dict(ROUTE, steps=ROUTE['steps'][:7] + [
            {'id': 'mausoleum', 'zone': 'G1_8', 'also': ['G1_7'], 'name': 'Мавзолей претора'},
            {'id': 'tomb', 'zone': 'G1_9', 'also': ['G1_7'], 'name': 'Супружеская гробница'},
        ], goals=ROUTE['goals'][:2] + [
            {'id': 'weapon-better', 'slot': 'weapon', 'title': 'Арбалет получше', 'need': 'mausoleum'}])
        base = RUN_LINES + RUN_TAIL + zone('21:39:18', 7, 'G1_7', 'Кладбище Вечных')
        peek = base + zone('21:43:44', 8, 'G1_9', 'Супружеская гробница')
        _, view, _ = build(peek, plan=plan)
        self.assertEqual(view['step']['id'], 'tomb')
        back = peek + zone('21:44:03', 7, 'G1_7', 'Кладбище Вечных') + zone('21:44:30', 9, 'G1_8', 'Мавзолей претора')
        _, view, _ = build(back, [('weapon-crossbow', 2)], plan=plan)
        self.assertEqual(view['step']['id'], 'mausoleum')
        self.assertTrue(view['onStep'])
        self.assertEqual(view['slots'][0]['next']['urgency'], 'due')
        self.assertEqual(view['overdue'], [])
        hub = back + zone('22:00:47', 7, 'G1_7', 'Кладбище Вечных')
        _, view, _ = build(hub, plan=plan)
        self.assertEqual(view['step']['id'], 'mausoleum')
        self.assertTrue(view['onStep'])
        _, view, _ = build(hub + zone('22:10:00', 8, 'G1_9', 'Супружеская гробница'), plan=plan)
        self.assertEqual(view['step']['id'], 'tomb')
        _, view, _ = build(hub + zone('22:10:00', 8, 'G1_9', 'Супружеская гробница')
                           + zone('22:20:00', 7, 'G1_7', 'Кладбище Вечных')
                           + zone('22:21:00', 9, 'G1_8', 'Мавзолей претора'), plan=plan)
        self.assertEqual(view['step']['id'], 'tomb')

    def test_touch_points_are_checked_from_the_log(self):
        steps = [dict(s) for s in ROUTE['steps']]
        steps[6]['touch'] = [{'zone': 'G1_8', 'name': 'Мавзолей претора'},
                             {'zone': 'G1_9', 'name': 'Супружеская гробница'}]
        plan = dict(ROUTE, steps=steps, rules=['Точки активирую сразу'],
                    goals=ROUTE['goals'][:1] + [dict(ROUTE['goals'][1], vendor=True)])
        base = RUN_LINES + RUN_TAIL + zone('21:39:18', 7, 'G1_7', 'Кладбище Вечных')
        _, view, _ = build(base, plan=plan)
        self.assertEqual(view['step']['id'], 'cemetery')
        self.assertEqual([t['done'] for t in view['step']['touch']], [False, False])
        # правил забега и напоминания «к торговцу» в программе больше нет: старые поля плана ни на что не влияют
        self.assertFalse({'rules', 'vendor'} & set(view))
        self.assertNotIn('vendor', goal(view, 'skill-flash'))
        peek = base + zone('21:43:44', 8, 'G1_9', 'Супружеская гробница') + zone('21:44:03', 7, 'G1_7', 'Кладбище Вечных')
        _, view, _ = build(peek, plan=plan, moves=['cemetery'])
        self.assertEqual([(t['name'], t['done']) for t in view['step']['touch']],
                         [('Мавзолей претора', False), ('Супружеская гробница', True)])
        _, view, _ = build(peek + [lvl('21:46:11', 6)], plan=plan)
        self.assertEqual((view['ready'][0]['id'], view['ready'][0]['fact']), ('skill-flash', None))

    def test_short_visit_to_touch_point_does_not_switch_step(self):
        """Кладбище: заглянули в обе гробницы ради точек, шаг остался; задержались — сменился."""
        steps = [dict(s) for s in ROUTE['steps'][:7]] + [
            {'id': 'mausoleum', 'zone': 'G1_8', 'also': ['G1_7'], 'name': 'Мавзолей претора'},
            {'id': 'tomb', 'zone': 'G1_9', 'also': ['G1_7'], 'name': 'Супружеская гробница'}]
        steps[6]['touch'] = [{'zone': 'G1_8', 'name': 'Мавзолей претора'},
                             {'zone': 'G1_9', 'name': 'Супружеская гробница'}]
        plan, _ = core.norm_plan(dict(ROUTE, steps=steps, goals=ROUTE['goals'][:2]))
        base = RUN_LINES + RUN_TAIL + zone('21:39:18', 7, 'G1_7', 'Кладбище Вечных')

        def at(lines, clock):
            parser, run = core.LogParser(), core.Run()
            for line in lines:
                for ev in parser.feed(line):
                    if ev['type'] == 'start':
                        run = core.Run(core.run_id(ev['ts']), ev['ts'])
                    else:
                        run.events.append(ev)
            return core.derive(plan, run, core.line_ts('%s %s x' % (DAY, clock)))

        # только что зашли в Мавзолей: шаг прежний, идёт отсчёт, точка уже отмечена
        peek8 = base + zone('21:44:30', 9, 'G1_8', 'Мавзолей претора')
        view = at(peek8, '21:44:40')
        self.assertEqual(view['step']['id'], 'cemetery')
        self.assertTrue(view['onStep'])
        # заход называет шаг, которым он станет: страница сразу показывает его карточку
        self.assertEqual(view['pending'], {'id': 'mausoleum', 'name': 'Мавзолей претора',
                                           'at': core.line_ts('%s 21:45:10 x' % DAY)})
        self.assertEqual([t['done'] for t in view['step']['touch']], [True, False])
        # вышли через 15 секунд, заглянули во вторую гробницу на 19 секунд, вернулись
        both = (peek8 + zone('21:44:45', 7, 'G1_7', 'Кладбище Вечных')
                + zone('21:45:00', 8, 'G1_9', 'Супружеская гробница')
                + zone('21:45:19', 7, 'G1_7', 'Кладбище Вечных'))
        view = at(both, '21:50:00')
        self.assertEqual(view['step']['id'], 'cemetery')
        self.assertIsNone(view['pending'])
        self.assertEqual([t['done'] for t in view['step']['touch']], [True, True])
        # зашли в Мавзолей всерьёз: через 40 секунд шаг сменился
        real = both + zone('21:52:00', 9, 'G1_8', 'Мавзолей претора')
        self.assertEqual(at(real, '21:52:39')['step']['id'], 'cemetery')
        self.assertEqual(at(real, '21:52:40')['step']['id'], 'mausoleum')
        self.assertIsNone(at(real, '21:52:40')['pending'])
        # обычный переход на следующий шаг (не точка, без перепрыгивания) — сразу
        nxt = real + zone('22:30:00', 7, 'G1_7', 'Кладбище Вечных') + zone('22:31:00', 8, 'G1_9', 'Супружеская гробница')
        self.assertEqual(at(nxt, '22:31:01')['step']['id'], 'tomb')

    def test_time_out_of_the_game_is_not_time_in_the_zone(self):
        """Зашли на карту шага впереди и вышли из игры раньше порога: отсчёта нет и шаг не меняется, сколько
        бы игра ни была закрыта. Вернулись на ту же карту — заход новый, порог ему с начала."""
        steps = [dict(s) for s in ROUTE['steps'][:7]] + [
            {'id': 'mausoleum', 'zone': 'G1_8', 'also': ['G1_7'], 'name': 'Мавзолей претора'},
            {'id': 'tomb', 'zone': 'G1_9', 'name': 'Супружеская гробница'},
            {'id': 'lachlann', 'zone': 'G1_7', 'name': 'Лакланн'},
            {'id': 'hunting', 'zone': 'G1_11', 'name': 'Охотничьи угодья'}]
        steps[6]['touch'] = [{'zone': 'G1_8'}]
        plan, _ = core.norm_plan(dict(ROUTE, steps=steps, goals=ROUTE['goals'][:2]))
        base = RUN_LINES + RUN_TAIL + zone('21:39:18', 7, 'G1_7', 'Кладбище Вечных')
        ts = lambda clock: core.line_ts('%s %s x' % (DAY, clock))   # noqa: E731

        def at(lines, clock):
            parser, run = core.LogParser(), core.Run()
            for line in lines:
                for ev in parser.feed(line):
                    if ev['type'] == 'start':
                        run = core.Run(core.run_id(ev['ts']), ev['ts'])
                    else:
                        run.events.append(ev)
            return core.derive(plan, run, ts(clock))

        card = lambda view, sid: next(c for c in view['cards'] if c['id'] == sid)   # noqa: E731
        closing = lambda clock: '%s %s 1000 abcd [INFO Client 1] Closing game gracefully' % (DAY, clock)   # noqa: E731
        opening = lambda clock: '%s %s ***** LOG FILE OPENING *****' % (DAY, clock)                       # noqa: E731
        # зашли в Мавзолей (точка перехода шага): идёт отсчёт
        visit = base + zone('21:44:30', 9, 'G1_8', 'Мавзолей претора')
        view = at(visit, '21:44:39')
        self.assertEqual((view['step']['id'], view['pending']['id'], view['run']['paused']), ('cemetery', 'mausoleum', False))
        # на десятой секунде игру закрыли: героя в игре нет — отсчёта нет, пересчитывать нечего
        closed = visit + [closing('21:44:40')]
        view = at(closed, '21:44:45')
        self.assertEqual((view['step']['id'], view['pending'], view['recheckAt'], view['run']['paused']),
                         ('cemetery', None, None, True))
        # игра закрыта час — шаг прежний: время вне игры временем в зоне не считается
        view = at(closed, '22:44:40')
        self.assertEqual((view['step']['id'], view['pending']), ('cemetery', None))
        self.assertIsNone(card(view, 'mausoleum').get('at'))
        # то же — выход к списку героев и вылет игры (о вылете говорит строка следующего запуска)
        self.assertEqual(at(visit + [src('21:44:40', '(unknown)')], '22:44:40')['step']['id'], 'cemetery')
        crashed = visit + ['%s 21:44:38 1000 abcd [INFO Client 1] обычная строка' % DAY, opening('22:50:00')]
        view = at(crashed, '22:50:05')
        self.assertEqual((view['step']['id'], view['pending'], view['run']['paused']), ('cemetery', None, True))
        # вернулись на ту же карту: заход новый, порог ему с начала
        back = closed + [opening('22:50:00')] + zone('22:51:00', 9, 'G1_8', 'Мавзолей претора')
        view = at(back, '22:51:10')
        self.assertEqual((view['step']['id'], view['pending']),
                         ('cemetery', {'id': 'mausoleum', 'name': 'Мавзолей претора', 'at': ts('22:51:40')}))
        self.assertEqual(at(back, '22:51:39')['step']['id'], 'cemetery')
        view = at(back, '22:51:40')
        self.assertEqual((view['step']['id'], view['pending']), ('mausoleum', None))
        # время шага — со второго входа; десять секунд первого захода остались прежнему шагу, час вне игры — ничей
        self.assertEqual((card(view, 'cemetery')['took'], card(view, 'mausoleum')['took']), (322, 40))
        # вернулись в город (вышли к списку героев вместо портала): заход за точкой шагом так и не стал
        town = visit + [src('21:44:45', '(unknown)')] + zone('21:44:50', 15, 'G1_town', 'Лагерь Клирфелл')
        self.assertEqual(at(town, '21:50:00')['step']['id'], 'cemetery')

        # «Заглянули и вернулись» считает так же. Гробница → кладбище: следующий шаг — сразу; через 8 секунд
        # игру закрыли на час, вернулись в город и пошли обратно в гробницу — на кладбище только заглянули.
        walk = (base + zone('21:46:00', 9, 'G1_8', 'Мавзолей претора') + zone('21:50:00', 8, 'G1_9', 'Супружеская гробница')
                + zone('22:00:00', 7, 'G1_7', 'Кладбище Вечных'))
        self.assertEqual(at(walk, '22:00:03')['step']['id'], 'lachlann')
        away = walk + [closing('22:00:08'), opening('23:10:00')]
        self.assertEqual(at(away, '23:10:05')['step']['id'], 'lachlann')
        home = away + zone('23:10:30', 15, 'G1_town', 'Лагерь Клирфелл')
        self.assertEqual(at(home + zone('23:11:00', 8, 'G1_9', 'Супружеская гробница'), '23:12:00')['step']['id'], 'tomb')
        # вернулись на кладбище и снова ушли раньше порога — всё ещё заглянули; задержались — перешли
        again = away + zone('23:10:30', 7, 'G1_7', 'Кладбище Вечных')
        self.assertEqual(at(again + zone('23:10:40', 8, 'G1_9', 'Супружеская гробница'), '23:12:00')['step']['id'], 'tomb')
        self.assertEqual(at(again + zone('23:11:20', 8, 'G1_9', 'Супружеская гробница'), '23:12:00')['step']['id'], 'lachlann')

    def test_step_can_be_switched_at_once_during_a_visit(self):
        """Кнопка «сменить шаг» во время захода: шаг меняется сразу, отсчёт пропадает, обязательный
        босс оставленного шага отмечается, как при обычном переходе; время шага — от входа на карту."""
        steps = [dict(s) for s in ROUTE['steps'][:7]] + [
            {'id': 'mausoleum', 'zone': 'G1_8', 'also': ['G1_7'], 'name': 'Мавзолей претора'}]
        steps[6]['touch'] = [{'zone': 'G1_8', 'name': 'Мавзолей претора'}]
        goals = ROUTE['goals'][:2] + [{'id': 'boss-guard', 'kind': 'boss', 'must': True, 'title': 'Страж',
                                       'need': 'cemetery'}]
        plan, _ = core.norm_plan(dict(ROUTE, steps=steps, goals=goals))
        lines = (RUN_LINES + RUN_TAIL + zone('21:39:18', 7, 'G1_7', 'Кладбище Вечных')
                 + zone('21:44:30', 9, 'G1_8', 'Мавзолей претора'))
        ts = lambda clock: core.line_ts('%s %s x' % (DAY, clock))   # noqa: E731

        def at(lines, clock, moves=()):
            parser, run = core.LogParser(), core.Run()
            for line in lines:
                for ev in parser.feed(line):
                    if ev['type'] == 'start':
                        run = core.Run(core.run_id(ev['ts']), ev['ts'])
                    else:
                        run.events.append(ev)
            run.moves = [{'ts': ts(c), 'step': s} for c, s in moves]
            return core.derive(plan, run, ts(clock))

        boss = lambda view: next(g for g in view['bosses'] if g['id'] == 'boss-guard')   # noqa: E731
        card = lambda view, sid: next(c for c in view['cards'] if c['id'] == sid)          # noqa: E731
        # десять секунд на новой карте: шаг прежний, босс ещё не отмечен
        view = at(lines, '21:44:40')
        self.assertEqual((view['step']['id'], view['pending']['id'], boss(view)['urgency']),
                         ('cemetery', 'mausoleum', 'due'))
        # нажали кнопку на 12-й секунде: шаг сменился, ждать больше нечего, босс закрыт переходом
        pressed = [('21:44:42', 'mausoleum')]
        view = at(lines, '21:44:45', pressed)
        self.assertEqual((view['step']['id'], view['pending']), ('mausoleum', None))
        self.assertEqual((boss(view)['urgency'], boss(view)['closedBy']), ('done', 'pass'))
        # отсчёта нет, но по истечении порога программа пересчитает время шага сама (см. ниже)
        self.assertEqual(view['recheckAt'], ts('21:45:10'))
        self.assertEqual(at(lines, '21:44:40')['recheckAt'], ts('21:45:10'))
        self.assertIsNone(at(lines, '21:46:00', pressed)['recheckAt'])
        # ушли в город раньше порога — шаг всё равно остаётся новым: кнопка важнее таймера
        gone = lines + zone('21:44:50', 15, 'G1_town', 'Лагерь Клирфелл')
        self.assertEqual(at(gone, '21:50:00', pressed)['step']['id'], 'mausoleum')
        # остались — после порога шаг считается начатым со входа на карту, а не с нажатия
        view = at(lines, '21:46:00', pressed)
        self.assertEqual(view['step']['id'], 'mausoleum')
        entered = at(lines, '21:46:00')          # тот же заход без кнопки: сменился сам по таймеру
        self.assertEqual(card(view, 'mausoleum')['at'], card(entered, 'mausoleum')['at'])
        self.assertEqual(card(view, 'mausoleum')['took'], 90)   # с 21:44:30 по 21:46:00

    def test_peek_into_the_next_step_and_back_is_not_a_switch(self):
        """Переход на следующий шаг — сразу. Но заглянули в его зону меньше чем на порог и вернулись в зону
        шага, с которого ушли, — перехода не было: шаг прежний, его обязательный босс снова не отмечен."""
        steps = [dict(s) for s in ROUTE['steps'][:7]] + [
            {'id': 'mausoleum', 'zone': 'G1_8', 'also': ['G1_7'], 'name': 'Мавзолей претора'},
            {'id': 'tomb', 'zone': 'G1_9', 'name': 'Супружеская гробница'},
            {'id': 'lachlann', 'zone': 'G1_7', 'name': 'Лакланн'},
            {'id': 'hunting', 'zone': 'G1_11', 'name': 'Охотничьи угодья'}]
        goals = ROUTE['goals'][:2] + [{'id': 'boss-asinia', 'kind': 'boss', 'must': True, 'title': 'Азиния', 'need': 'tomb'}]
        plan, _ = core.norm_plan(dict(ROUTE, steps=steps, goals=goals))
        base = (RUN_LINES + RUN_TAIL + zone('21:39:18', 7, 'G1_7', 'Кладбище Вечных')
                + zone('21:41:00', 9, 'G1_8', 'Мавзолей претора') + zone('21:50:00', 8, 'G1_9', 'Супружеская гробница'))
        ts = lambda clock: core.line_ts('%s %s x' % (DAY, clock))   # noqa: E731

        def at(lines, clock):
            parser, run = core.LogParser(), core.Run()
            for line in lines:
                for ev in parser.feed(line):
                    if ev['type'] == 'start':
                        run = core.Run(core.run_id(ev['ts']), ev['ts'])
                    else:
                        run.events.append(ev)
            return core.derive(plan, run, ts(clock))

        boss = lambda view: next(g for g in view['bosses'] if g['id'] == 'boss-asinia')['urgency']   # noqa: E731
        card = lambda view, sid: next(c for c in view['cards'] if c['id'] == sid)                   # noqa: E731
        self.assertEqual(at(base, '21:59:00')['step']['id'], 'tomb')
        # вышли на кладбище: следующий шаг — сразу, босс гробницы отмечен переходом
        out = base + zone('22:00:00', 7, 'G1_7', 'Кладбище Вечных')
        view = at(out, '22:00:03')
        self.assertEqual((view['step']['id'], view['pending'], boss(view)), ('lachlann', None, 'done'))
        # через 6 секунд вернулись в гробницу: шаг снова её, босс снова не отмечен, время шага не рвалось
        back = out + zone('22:00:06', 8, 'G1_9', 'Супружеская гробница')
        view = at(back, '22:00:10')
        self.assertEqual((view['step']['id'], boss(view)), ('tomb', 'due'))
        self.assertEqual(card(view, 'tomb')['took'], 610)        # с 21:50:00 по 22:00:10
        self.assertIsNone(card(view, 'lachlann').get('at'))
        # город и снова гробница — шаг её; вышли на кладбище всерьёз — «Лакланн»
        again = back + zone('22:00:20', 15, 'G1_town', 'Лагерь Клирфелл') + zone('22:01:00', 8, 'G1_9', 'Супружеская гробница')
        self.assertEqual(at(again, '22:06:59')['step']['id'], 'tomb')
        real = again + zone('22:07:00', 7, 'G1_7', 'Кладбище Вечных')
        self.assertEqual(at(real, '22:07:01')['step']['id'], 'lachlann')
        # пробыли на кладбище две минуты и вернулись в гробницу: переход состоялся, назад шаг не идёт
        self.assertEqual(at(real + zone('22:09:00', 8, 'G1_9', 'Супружеская гробница'), '22:10:00')['step']['id'], 'lachlann')
        # город между заходом и возвратом не в счёт: заглянули, ушли в город, вернулись в гробницу — шаг её
        town = out + zone('22:00:10', 15, 'G1_town', 'Лагерь Клирфелл')
        self.assertEqual(at(town, '22:00:30')['step']['id'], 'lachlann')
        self.assertEqual(at(town + zone('22:01:10', 8, 'G1_9', 'Супружеская гробница'), '22:02:00')['step']['id'], 'tomb')
        # два коротких захода подряд — всё ещё «заглянули»; а задержались на кладбище на порог — перешли
        twice = town + zone('22:01:10', 7, 'G1_7', 'Кладбище Вечных') + zone('22:01:20', 15, 'G1_town', 'Лагерь Клирфелл')
        self.assertEqual(at(twice + zone('22:02:00', 8, 'G1_9', 'Супружеская гробница'), '22:03:00')['step']['id'], 'tomb')
        stayed = town + zone('22:01:10', 7, 'G1_7', 'Кладбище Вечных') + zone('22:02:10', 15, 'G1_town', 'Лагерь Клирфелл')
        self.assertEqual(at(stayed + zone('22:03:00', 8, 'G1_9', 'Супружеская гробница'), '22:04:00')['step']['id'], 'lachlann')
        # заглянули и пошли дальше, а не назад: переход состоялся
        on = out + zone('22:00:06', 10, 'G1_11', 'Охотничьи угодья')
        self.assertEqual(at(on, '22:00:07')['step']['id'], 'hunting')
        # шаг сменили кнопкой — это уже не «заглянули»: возврат в прежнюю зону шаг не вернёт
        parser, run = core.LogParser(), core.Run()
        for line in back:
            for ev in parser.feed(line):
                if ev['type'] == 'start':
                    run = core.Run(core.run_id(ev['ts']), ev['ts'])
                else:
                    run.events.append(ev)
        run.moves = [{'ts': ts('22:00:04'), 'step': 'lachlann'}]
        self.assertEqual(core.derive(plan, run, ts('22:00:10'))['step']['id'], 'lachlann')

    def test_jump_over_steps_needs_time_too(self):
        """Заход в зону далеко впереди по маршруту без пометки «точка» тоже не меняет шаг сразу."""
        lines = RUN_LINES + zone('20:41:00', 7, 'G1_7', 'Кладбище Вечных') + zone('20:41:10', 4, 'G1_4', 'Грельвуд')
        _, view, _ = build(lines, plan=ROUTE)
        self.assertEqual(view['step']['id'], 'grelwood-1')
        _, view, _ = build(RUN_LINES + zone('20:41:00', 7, 'G1_7', 'Кладбище Вечных')
                           + zone('20:45:00', 15, 'G1_town', 'Лагерь Клирфелл'), plan=ROUTE)
        self.assertEqual(view['step']['id'], 'cemetery')

    def test_reward_goal_marks_itself_from_the_log(self):
        def points(t):
            return ['%s %s 1000 abcd [INFO Client 1] : Вы получили очков пассивных умений: 2.' % (DAY, t),
                    '%s %s 1000 abcd [INFO Client 1] : Вы получили 2 очка пассивных умений для набора оружия.' % (DAY, t)]
        plan = dict(ROUTE, goals=ROUTE['goals'] + [
            {'id': 'pts', 'group': 'Пассивки', 'title': 'Босс: +2 очка', 'reward': 'passive_points', 'need': 'tangle'}])
        full = RUN_LINES + RUN_TAIL
        run, view, _ = build(full, plan=plan)
        g = goal(view, 'pts')
        self.assertTrue(g['auto'])
        self.assertEqual(g['urgency'], 'due')
        # очки, полученные до шага цели, эту цель не закрывают
        early = upto(full, gen('21:13:41', 15, 'G1_town')) + points('21:10:00')
        _, view, _ = build(early + full[len(upto(full, gen('21:13:41', 15, 'G1_town'))):], plan=plan)
        self.assertEqual(goal(view, 'pts')['urgency'], 'due')
        # очки на своём шаге: две строки лога дают одно событие, цель закрыта
        run, view, _ = build(full + points('21:30:00'), plan=plan)
        self.assertEqual(len([e for e in run.events if e['type'] == 'reward']), 2)
        self.assertEqual(goal(view, 'pts')['urgency'], 'done')
        self.assertEqual(view['history'][0]['text'], 'Награда: очки пассивных умений: +2')

    def test_reward_with_a_choice_is_marked_by_the_line_of_any_option(self):
        """У награды с выбором коды свойств свои у каждого варианта: награда взята, какой бы вариант ни выбрали."""
        plan = dict(ROUTE, goals=ROUTE['goals'] + [
            {'id': 'draught', 'group': 'Награды', 'title': 'Яд: 25% увеличение порога оглушения',
             'reward': ['stun_threshold_+%', 'mana_regeneration_rate_+%'], 'need': 'tangle'}])
        full = RUN_LINES + RUN_TAIL
        _, view, _ = build(full, plan=plan)
        self.assertEqual((goal(view, 'draught')['auto'], goal(view, 'draught')['urgency']), (True, 'due'))
        _, view, _ = build(full + [reward('21:30:00', '25% повышение скорости регенерации маны')], plan=plan)
        self.assertEqual(goal(view, 'draught')['urgency'], 'done')
        # чужая награда эту цель не закрывает
        _, view, _ = build(full + [reward('21:30:00', '+10% к сопротивлению холоду')], plan=plan)
        self.assertEqual(goal(view, 'draught')['urgency'], 'due')

    def test_a_reward_in_percent_reaches_the_model_once(self):
        """«25% повышение скорости регенерации маны» суммой статов не сложить: цель, которую отметил игрок, отдаёт модели строку награды (gainedRows) —
        свойство игры и число; строку, что написал лог, модель читает из него самого."""
        goal = {'id': 'draught', 'title': 'Вытяжка: 25% повышение скорости регенерации маны', 'need': 'grelwood', 'reward': 'mana_regeneration_rate_+%',
                'gift': {'keys': ['mana_regeneration_rate_+%'], 'text': '25% повышение скорости регенерации маны'}}
        plan = dict(PLAN, goals=PLAN['goals'] + [goal])
        rows = lambda lines, *marks: build(RUN_LINES + lines, marks, plan=plan)[1]['gainedRows']       # noqa: E731
        self.assertEqual(rows([]), [])
        self.assertEqual(rows([], ('draught', 2)), [{'type': 'reward', 'keys': ['mana_regeneration_rate_+%'], 'text': '25% повышение скорости регенерации маны'}])
        self.assertEqual(rows([reward('21:30:00', '25% повышение скорости регенерации маны')]), [])

    def test_reward_is_recognised_in_any_client_language(self):
        # Награда в плане — код свойства игры; строку лога английского клиента он узнаёт так же, как русскую
        en = logtext.LogText({'msg': {'ReceivedStatBonusWithName': '{0} has received {1}.'},
                              'stat': {'stun_threshold_+%': ['{0}% increased Stun Threshold']}}, 'en')
        plan = dict(ROUTE, goals=ROUTE['goals'] + [
            {'id': 'draught', 'group': 'Награды', 'title': 'Яд', 'reward': 'stun_threshold_+%', 'need': 'tangle'}])
        full = RUN_LINES + RUN_TAIL
        line = '%s 21:30:00 1000 abcd [INFO Client 1] : Hero has received 25%% increased [StunThreshold|Stun Threshold].' % DAY
        _, view, _ = build(full + [line], plan=plan, text=en)
        self.assertEqual(goal(view, 'draught')['urgency'], 'done')
        self.assertIn('Награда: 25% increased Stun Threshold', [h['text'] for h in view['history']])
        # та же строка русского клиента — тот же код
        _, view, _ = build(full + [reward('21:30:00', '25% увеличение [StunThreshold|порога оглушения]')], plan=plan)
        self.assertEqual(goal(view, 'draught')['urgency'], 'done')

    def test_two_reward_goals_on_neighbour_steps(self):
        def points(t):
            return ['%s %s 1000 abcd [INFO Client 1] : Вы получили 2 очка пассивных умений для набора оружия.' % (DAY, t)]
        plan = dict(ROUTE, goals=ROUTE['goals'] + [
            {'id': 'boss', 'group': 'Пассивки', 'title': 'Босс', 'reward': 'passive_points', 'need': 'tangle'},
            {'id': 'hut', 'group': 'Пассивки', 'title': 'Хижина', 'reward': 'passive_points', 'need': 'cemetery'}])
        full = RUN_LINES + RUN_TAIL
        cem = zone('21:39:18', 7, 'G1_7', 'Кладбище Вечных')
        # первая награда на шаге босса закрывает босса, вторая на следующем шаге — хижину
        _, view, _ = build(full + points('21:30:00'), plan=plan)
        # награда привязана к карте: до своего шага она не «ищу», а «позже»
        self.assertEqual([goal(view, x)['urgency'] for x in ('boss', 'hut')], ['done', 'early'])
        self.assertEqual(goal(view, 'hut')['since'], 'с шага «Кладбище Вечных»')
        _, view, _ = build(full + points('21:30:00') + cem + points('21:45:00'), plan=plan)
        self.assertEqual([goal(view, x)['urgency'] for x in ('boss', 'hut')], ['done', 'done'])
        # босса пропустили: награда на следующем шаге относится к хижине, а не к боссу
        _, view, _ = build(full + cem + points('21:45:00'), plan=plan)
        self.assertEqual([goal(view, x)['urgency'] for x in ('boss', 'hut')], ['overdue', 'done'])
        # награду за хижину забрали позже, уже уйдя дальше: она всё равно её закрывает
        later = full + points('21:30:00') + cem + zone('21:50:00', 9, 'G1_8', 'Мавзолей претора') + points('21:55:00')
        _, view, _ = build(later, plan=plan)
        self.assertEqual([goal(view, x)['urgency'] for x in ('boss', 'hut')], ['done', 'done'])

    def test_reach_level_goal_marks_itself(self):
        plan = dict(ROUTE, goals=ROUTE['goals'] + [
            {'id': 'hero-6', 'group': 'Уровень', 'title': '6 уровень героя', 'reach': 6, 'need': 'tangle'}])
        full = RUN_LINES + RUN_TAIL
        _, view, _ = build(full, plan=plan)
        g = goal(view, 'hero-6')
        self.assertTrue(g['auto'])
        self.assertEqual(g['urgency'], 'due')
        _, view, _ = build(full + [lvl('21:35:00', 6)], plan=plan)
        self.assertEqual(goal(view, 'hero-6')['urgency'], 'done')
        _, view, _ = build(full + zone('21:39:18', 7, 'G1_7', 'Кладбище Вечных'), plan=plan)
        self.assertEqual(goal(view, 'hero-6')['urgency'], 'overdue')

    def test_new_instance_is_noted(self):
        _, view, _ = build(upto(RUN_LINES + RUN_TAIL, gen('20:49:14', 5, 'G1_5')), plan=ROUTE)
        self.assertEqual(view['history'][0]['text'], 'Грельвуд · зона 4 · новая копия')
        texts = [h['text'] for h in view['history']]
        self.assertIn('Мрачные заросли · зона 6', texts)
        self.assertEqual(texts.count('Грельвуд · зона 4'), 2)


# Вещи меняют по одной, срок у каждой цели свой: самострел и гранаты в ходу по испытание включительно
# (until), скипетр со щитом и скелеты — с шага «После вознесения» (use): до него их собирают в запас.
# Шаг «После вознесения» своей зоны не имеет — он наступает по строке лога.
KITS = {
    'title': 'смена вещей',
    'slots': [{'id': 'weapon', 'name': 'Оружие'}, {'id': 'offhand', 'name': 'Вторая рука'}],
    'steps': [
        {'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
        {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл'},
        {'id': 'vastiri', 'zone': 'G2_1', 'name': 'Окраины Вастири'},
        {'id': 'trial', 'zone': 'G2_13', 'name': 'Испытание Сехем'},
        {'id': 'after', 'event': 'ascend', 'name': 'После вознесения',
         'notes': ['Надеть скипетр и щит']},
        {'id': 'next', 'zone': 'G2_4', 'name': 'Дальше'},
    ],
    'goals': [
        {'id': 'bow-1', 'slot': 'weapon', 'until': 'trial', 'title': 'Самострел', 'need': 'clearfell'},
        {'id': 'bow-2', 'slot': 'weapon', 'until': 'trial', 'title': 'Самострел лучше', 'need': 'vastiri'},
        {'id': 'sc-any', 'slot': 'weapon', 'use': 'after', 'title': 'Скипетр', 'need': 'trial'},
        {'id': 'sc-spirit', 'slot': 'weapon', 'use': 'after', 'title': 'Скипетр: префикс духа', 'need': 'trial'},
        {'id': 'sc-plus2', 'slot': 'weapon', 'use': 'after', 'title': 'Скипетр: суффикс +2', 'need': 'next',
         'opens': 25},
        {'id': 'shield', 'slot': 'offhand', 'use': 'after', 'title': 'Щит', 'from': 'vastiri', 'need': 'trial'},
        {'id': 'grenade', 'group': 'Навыки', 'kind': 'skill', 'until': 'trial', 'title': 'Граната', 'need': 'clearfell'},
        {'id': 'multishot', 'group': 'Навыки', 'kind': 'support', 'until': 'trial', 'title': 'Залповый огонь',
         'for': 'grenade', 'need': 'clearfell'},
        {'id': 'gem5', 'group': 'Навыки', 'kind': 'gem', 'until': 'trial', 'title': '5 уровень камня', 'for': 'grenade',
         'need': 'vastiri'},
        {'id': 'skeleton', 'group': 'Навыки', 'kind': 'skill', 'use': 'after', 'title': 'Скелеты', 'need': 'after'},
        {'id': 'gold', 'group': 'Ресурсы', 'kind': 'resource', 'title': 'Золото', 'need': 'trial'},
        {'id': 'ring', 'group': 'Ресурсы', 'title': 'Кольцо на первый акт', 'need': 'clearfell',
         'until': 'clearfell'},
    ],
}

ACT1 = zone('20:07:03', 1, 'G1_1', 'Берег реки') + [lvl('20:09:17', 2)] + zone('20:10:55', 2, 'G1_2', 'Клирфелл')
ACT2 = ACT1 + zone('22:00:00', 16, 'G2_1', 'Окраины Вастири')
TRIAL = ACT2 + zone('23:00:00', 22, 'G2_13', 'Испытание Сехем')


def tile(view, slot):
    return next(s for s in view['slots'] if s['id'] == slot)


def stash_tile(view, slot):
    return next(t for st in view['stash'] for t in st['tiles'] if t['id'] == slot)


def worn_line(view, slot='weapon'):
    """Линия слота, которая сейчас в ходу: шаг, с которого носят то, что в слоте (None — с самого начала)."""
    return next((r['line'] for r in view['holders'] if r.get('slot') == slot), None)


def group(view, name):
    return [g['id'] for grp in view['groups'] if grp['name'] == name for g in grp['goals']]


class GemDropTest(unittest.TestCase):
    """Умение без шага «Надеть» берут когда угодно, но не раньше, чем падает неогранённый камень его уровня (opens — с
    какой зоны, gamedata.uncut_zone): до того оно «позже · с зоны N», а не «нет» с рамкой «можно взять» с первой зоны
    (их слова 2026-12-15: «те у кого нет срока наоборот значит их можно поставить хоть на последней карте»)."""

    def state(self, log):
        plan = dict(KITS, goals=KITS['goals'] + [{'id': 'drain', 'group': 'Навыки', 'kind': 'skill', 'title': 'Извлечение',
                                                   'opens': 18}])
        _, view, problems = build(log, plan=plan)
        self.assertEqual(problems, [])
        b = next(r for r in view['holders'] if r['id'] == 'skill:drain')['base']
        x = b['next'] or b['later']
        return 'next' if b['next'] else 'later', x['urgency'], x['since']

    def test_waits_for_its_gem(self):
        # первый акт (зона 2): камень ещё не падает — «позже», с какой зоны
        self.assertEqual(self.state(ACT1), ('later', 'early', 'с зоны 16'))
        # зона 16 (с редкого чудовища — на два уровня выше): можно взять, но срока нет — не горит
        self.assertEqual(self.state(ACT2), ('next', 'seek', None))


class SwapTest(unittest.TestCase):
    def test_plan_is_valid(self):
        _, view, problems = build(ACT1, plan=KITS)
        self.assertEqual(problems, [])
        self.assertEqual((worn_line(view), 'kit' in view), (None, False))
        # шаги цели должны быть в маршруте; gear — описание вещи слота. Прежние комплекты (раздел kits,
        # поле kit у шага и у цели) больше не читаются: о них сказано, а не молча пропущено
        bad = dict(KITS, goals=KITS['goals'] + [
            {'id': 'x', 'title': 'x', 'kit': 'nope', 'from': 'nowhere', 'use': 'someday', 'until': 'never', 'gear': 'Sceptre'}])
        bad['steps'] = KITS['steps'] + [{'id': 'odd', 'event': 'boss', 'kit': 'ghost', 'name': 'Странный'}]
        bad['kits'] = {'djinn': {'name': 'Скипетр и щит', 'until': 'endgame'}}
        _, _, problems = build(ACT1, plan=bad)
        self.assertEqual(problems, [
            'Раздел kits больше не читается: с какого шага и по какой предмет или камень в ходу, говорит сама цель '
            '(use, until), что это за предмет — её поле gear',
            'Поле kit у целей больше не читается (1): срок у каждой цели свой — use и until',
            'Шаг «odd»: поле kit больше не читается — срок у каждой цели свой (use, until)',
            'Шаг «odd»: событие бывает только ascend, ascend2, ascend3, ascend4',
            'Цель «x»: нет шага «nowhere»', 'Цель «x»: нет шага «someday»', 'Цель «x»: нет шага «never»',
            'Цель «x»: gear — описание базы предмета слота («Sceptre», «Shield str_armour»)'])

    def test_every_goal_says_what_it_is(self):
        # Вид цели подписан у всех одинаково: слот предмета, умение, поддержка, уровень камня, ресурс.
        _, view, _ = build(ACT1, plan=KITS)
        self.assertEqual(tile(view, 'weapon')['next']['kind'], 'оружие')
        self.assertEqual(goal(view, 'shield')['kind'], 'вторая рука')
        grenade = goal(view, 'grenade')
        self.assertEqual(grenade['kind'], 'умение')
        self.assertEqual([(c['id'], c['kind']) for c in grenade['children']],
                         [('multishot', 'камень поддержки'), ('gem5', 'уровень камня')])
        self.assertEqual(goal(view, 'gold')['kind'], 'ресурс')
        self.assertIsNone(goal(view, 'ring')['kind'])
        _, view, _ = build(RUN_LINES + [lvl('21:00:00', 9)], plan=dict(PLAN, goals=PLAN['goals'] + [
            {'id': 'hero-7', 'group': 'Уровень', 'title': '7 уровень героя', 'reach': 7, 'need': 'grelwood'},
            {'id': 'cold', 'group': 'Награды', 'title': 'Босс', 'reward': 'base_cold_damage_resistance_%', 'need': 'clearfell'}]))
        self.assertEqual((goal(view, 'hero-7')['kind'], goal(view, 'cold')['kind']), ('уровень героя', 'награда'))

    def test_what_is_worn_later_waits_for_its_step(self):
        # Рюкзака нет. В слотах — то, что план ждёт сейчас: скипетр, который носят после вознесения, туда не лезет.
        _, view, _ = build(ACT1, [('sc-any', 1)], plan=KITS)
        weapon = tile(view, 'weapon')
        self.assertEqual(weapon['chain'], ['bow-1', 'bow-2'])
        self.assertEqual((weapon['next']['id'], weapon['next']['urgency']), ('bow-1', 'due'))
        self.assertIsNone(weapon['worn'])
        self.assertFalse(tile(view, 'offhand')['hasGoals'])
        # Вещь следующего периода — «позже» до шага, с которого её носят (поле from раньше него не в счёт); отметка
        # «в рюкзаке» прежних забегов (статус 1) её не закрывает.
        later = 'с шага «После вознесения»'
        self.assertEqual([(x, goal(view, x)['urgency'], goal(view, x)['since']) for x in ('sc-any', 'sc-plus2', 'shield')],
                         [('sc-any', 'early', later), ('sc-plus2', 'early', later), ('shield', 'early', later)])
        # Запас — только умения, которые возьмут позже; умение появится на своём шаге, его шаг страница называет и так.
        self.assertEqual([(s['line'], s['from'], [r['id'] for r in s['rows']]) for s in view['stash']],
                         [('after', 'После вознесения', ['skill:skeleton'])])
        self.assertEqual((goal(view, 'skeleton')['urgency'], goal(view, 'skeleton')['since'], goal(view, 'skeleton')['needName']),
                         ('early', None, 'После вознесения'))
        self.assertEqual(view['overdue'], [])
        self.assertNotIn('wear', view)

    def test_goal_window_opens_by_step_and_by_zone_level(self):
        # С шага периода вещь ищут, когда она уже бывает: +2 — на вещи с 25 уровня, а вещь с редкого чудовища на два
        # уровня выше зоны — значит, падает с зоны 23.
        after = TRIAL + [ascend('23:30:00')]
        marks = [('sc-any', 2), ('sc-spirit', 2)]
        _, view, _ = build(after, marks, plan=KITS)
        weapon = tile(view, 'weapon')
        self.assertEqual((weapon['worn']['id'], weapon['next'], weapon['later']['id'], weapon['later']['since']),
                         ('sc-spirit', None, 'sc-plus2', 'с зоны 23'))
        # зона 25 уже была: +2 ищут, даже когда вернулись в зону пониже
        deep = after + zone('23:40:00', 25, 'G2_8', 'Глубже') + zone('23:50:00', 20, 'G2_4', 'Дальше')
        _, view, _ = build(deep, marks, plan=KITS)
        weapon = tile(view, 'weapon')
        self.assertEqual((weapon['worn']['id'], weapon['next']['id'], weapon['later']), ('sc-spirit', 'sc-plus2', None))

    def test_until_drops_goal_silently(self):
        _, view, _ = build(ACT1, plan=KITS)
        self.assertEqual(goal(view, 'ring')['urgency'], 'due')
        _, view, _ = build(ACT2, plan=KITS)
        # срок годности вышел: цели нет ни в группе, ни в просроченных
        self.assertEqual(group(view, 'Ресурсы'), ['gold'])
        self.assertEqual([g['id'] for g in view['overdue']], ['bow-1', 'grenade', 'multishot'])

    def test_second_ascension_opens_its_own_step(self):
        # Испытание Хаоса делится так же, как испытание Сехем: шаг самого испытания и шаг «после»,
        # который наступает сам — по третьему взятому узлу восхождения.
        steps = KITS['steps'] + [
            {'id': 'chaos', 'zone': 'G3_10_Airlock', 'also': ['G3_10'], 'name': 'Испытание Хаоса'},
            {'id': 'after-chaos', 'event': 'ascend2', 'name': 'После испытания Хаоса'},
            {'id': 'later', 'zone': 'G3_6_2', 'name': 'Святилище'}]
        plan = dict(KITS, steps=steps)
        node = lambda t, name: ascend(t, 'AscendancySorceress3' + name)
        first = TRIAL + [node('23:30:00', 'Notable8'), node('23:30:01', 'Notable13')]
        _, view, problems = build(first, plan=plan)
        self.assertEqual(problems, [])
        # первое вознесение открывает только свой шаг
        self.assertEqual(view['step']['id'], 'after')
        trial = (first + zone('23:35:00', 20, 'G2_4', 'Дальше') + zone('23:40:00', 38, 'G3_10_Airlock', 'Храм Хаоса')
                 + zone('23:40:20', 38, 'G3_10', 'Испытание Хаоса'))
        _, view, _ = build(trial, plan=plan)
        self.assertEqual((view['step']['id'], view['onStep'], view['cards'][view['pos'] + 1]['event']),
                         ('chaos', True, 'ascend2'))
        # взяли третий узел прямо в испытании — наступил шаг «после», и мы на нём
        done = trial + [node('23:55:00', 'Notable9'), node('23:55:02', 'Notable16')]
        _, view, _ = build(done, plan=plan)
        self.assertEqual((view['step']['id'], view['onStep'], view['beyond']), ('after-chaos', True, False))
        self.assertEqual(view['cards'][7]['event'], 'ascend2')
        self.assertIn('Восхождение получено: 2-е', [h['text'] for h in view['history']])
        # вышли в храм — шаг тот же
        _, view, _ = build(done + zone('23:56:00', 38, 'G3_10_Airlock', 'Храм Хаоса'), plan=plan)
        self.assertEqual((view['step']['id'], view['beyond']), ('after-chaos', False))

    def test_ascension_swaps_what_is_worn(self):
        marks = [('bow-1', 2), ('gold', 2), ('sc-any', 1), ('shield', 1)]
        _, view, _ = build(TRIAL, marks, plan=KITS)
        # до вознесения в оружии — то, что в ходу с самого начала; вторая рука пуста
        self.assertEqual((view['step']['id'], worn_line(view), worn_line(view, 'offhand'), view['hero']['ascended']),
                         ('trial', None, None, False))
        # вещи, которые носят после вознесения, — «позже» до своего шага: рюкзака нет, отметка «в рюкзаке» ничего не значит
        self.assertEqual([(g['id'], g['urgency']) for g in view['step']['goals']],
                         [('sc-any', 'early'), ('sc-spirit', 'early'), ('shield', 'early'), ('gold', 'done')])
        self.assertTrue(all('wear' not in c and 'move' not in c for c in view['cards']))

        _, view, _ = build(TRIAL + [ascend('23:30:00')], marks, plan=KITS)
        # после вознесения в ходу то, что носят с шага «После вознесения», — в обоих слотах
        self.assertEqual((view['step']['id'], worn_line(view), worn_line(view, 'offhand'), view['hero']['ascended']),
                         ('after', 'after', 'after', True))
        self.assertTrue(view['onStep'])
        self.assertFalse(view['beyond'])
        card = view['cards'][4]
        self.assertEqual((card['act'], card['event'], card['state']), ('Акт 2', 'ascend', 'current'))
        self.assertEqual(view['stash'], [])
        # В плитках — то, что план ждёт теперь: самострел ушёл со своим периодом; скипетр и щит не надеты — срок их
        # (шаг испытания) позади, они горят.
        weapon = tile(view, 'weapon')
        self.assertEqual((weapon['worn'], weapon['bag']), (None, None))
        self.assertEqual((weapon['next']['id'], weapon['next']['urgency']), ('sc-any', 'overdue'))
        self.assertEqual(weapon['later']['id'], 'sc-plus2')
        self.assertEqual((tile(view, 'offhand')['next']['id'], tile(view, 'offhand')['bag']), ('shield', None))
        # Самострел и гранаты сняты: их невзятые цели не горят и в текущем состоянии не показываются…
        self.assertEqual([g['id'] for g in view['overdue']], ['sc-any', 'sc-spirit', 'shield'])
        self.assertEqual(group(view, 'Навыки'), ['skeleton'])
        self.assertEqual(goal(view, 'skeleton')['urgency'], 'due')
        # …но остаются для разбора: что взяли, что нет.
        # …сгруппированные по шагу, после которого сняты. Ресурс со сроком годности («Кольцо на первый
        # акт») сюда не идёт: он не был в ходу и снят молча.
        self.assertEqual([(r['id'], r['name']) for r in view['retired']], [('trial', 'Испытание Сехем')])
        self.assertEqual([(g['id'], g['urgency']) for g in view['retired'][0]['goals']],
                         [('bow-1', 'done'), ('grenade', 'expired'), ('multishot', 'expired'),
                          ('bow-2', 'expired'), ('gem5', 'expired')])
        texts = [h['text'] for h in view['history']]
        self.assertIn('Восхождение получено', texts)
        self.assertIn('С этого шага в ходу: Скипетр, Щит', texts)
        self.assertIn('Снято: Самострел · не взято: Самострел лучше, Граната, '
                      'Залповый огонь → Граната, 5 уровень камня → Граната', texts)

        _, view, _ = build(TRIAL + [ascend('23:30:00')], marks + [('sc-any', 2)], plan=KITS)
        weapon = tile(view, 'weapon')
        self.assertEqual((weapon['worn']['id'], weapon['bag']), ('sc-any', None))
        self.assertNotIn('wear', view)

    def test_ascension_is_also_seen_by_class_change(self):
        _, view, _ = build(TRIAL + [lvl('23:40:00', 23, 'Ученица Варашты')], plan=KITS)
        self.assertEqual((view['step']['id'], worn_line(view)), ('after', 'after'))
        self.assertTrue(view['hero']['ascended'])

    def test_hero_is_what_the_log_says(self):
        """Имя, класс и вознесение героя — из лога; того, что назвал билд, в них нет."""
        # до второго уровня лог героя не называет: ни имени, ни класса
        _, view, _ = build(zone('20:07:03', 1, 'G1_1', 'Берег реки'), plan=KITS)
        self.assertEqual(view['hero'], {'level': 1, 'name': None, 'cls': None, 'asc': None, 'ascNode': None, 'ascended': False})
        _, view, _ = build(TRIAL, plan=KITS)
        self.assertEqual((view['hero']['name'], view['hero']['cls'], view['hero']['asc']), ('Герой', 'Чародейка', None))
        # вознесение взято, новый уровень ещё не пришёл: слова в логе нет — есть взятый узел вознесения
        _, view, _ = build(TRIAL + [ascend('23:30:00')], plan=KITS)
        self.assertEqual((view['hero']['cls'], view['hero']['asc'], view['hero']['ascNode'], view['hero']['ascended']),
                         ('Чародейка', None, 'AscendancySorceress3Small1', True))
        # со следующим уровнем лог зовёт героя вознесением: класс остаётся классом, имя — именем
        _, view, _ = build(TRIAL + [ascend('23:30:00'), lvl('23:40:00', 3, 'Ученица Варашты')], plan=KITS)
        self.assertEqual((view['hero']['name'], view['hero']['cls'], view['hero']['asc'], view['hero']['level']),
                         ('Герой', 'Чародейка', 'Ученица Варашты', 3))

    def test_event_step_is_left_like_any_other(self):
        done = TRIAL + [ascend('23:30:00')]
        # следующая зона плана — обычный переход
        _, view, _ = build(done + zone('23:50:00', 23, 'G2_4', 'Дальше'), plan=KITS)
        self.assertEqual((view['step']['id'], view['onStep']), ('next', True))
        # зона, которой в плане нет: шаг «после вознесения» остался позади
        _, view, _ = build(done + zone('23:50:00', 23, 'G2_99', 'Неведомая'), [('sc-any', 1)], plan=KITS)
        self.assertEqual((view['pos'], view['onStep'], view['beyond']), (4, False, True))
        self.assertEqual(goal(view, 'sc-any')['urgency'], 'overdue')
        self.assertEqual([g['id'] for g in view['overdue']], ['sc-any', 'sc-spirit', 'shield', 'skeleton', 'gold'])
        # вознесение не отметилось в логе, а игрок ушёл дальше: вещи всё равно сменились
        _, view, _ = build(TRIAL + zone('23:50:00', 23, 'G2_4', 'Дальше'), plan=KITS)
        self.assertEqual((view['step']['id'], worn_line(view)), ('next', 'after'))

    def test_skill_granted_by_an_item_comes_with_it(self):
        # Скелет-воин идёт от скипетра: цель умения нужна, чтобы при нём жили камни поддержки,
        # а отмечается она сама — когда скипетр надет (не просто найден).
        plan = dict(KITS, goals=KITS['goals'] + [
            {'id': 'warrior', 'group': 'Навыки', 'kind': 'skill', 'use': 'after', 'title': 'Скелет-воин',
             'grantedBy': 'sc-any', 'need': 'after'},
            {'id': 'gasp', 'group': 'Навыки', 'kind': 'support', 'use': 'after', 'title': 'Последний вздох',
             'for': 'warrior', 'need': 'next'}])
        lines = TRIAL + [ascend('23:30:00')]
        _, view, problems = build(lines, [('sc-any', 1)], plan=plan)
        self.assertEqual(problems, [])
        row = holder(view, 'skill:warrior')
        self.assertEqual((row['base']['next']['id'], row['base']['next']['urgency'], row['base']['next']['locked']),
                         ('warrior', 'due', False))
        _, view, _ = build(lines, [('sc-any', 2)], plan=plan)
        row = holder(view, 'skill:warrior')
        self.assertEqual((row['base']['have']['id'], row['base']['have']['urgency'], row['base']['have']['locked']),
                         ('warrior', 'done', True))
        # умение держит сама вещь (locked) — нажатием его не снять; камень поддержки стоит при умении (его шаг впереди —
        # пока «позже»)
        self.assertEqual([(p['label'], p['later']['id'], p['next']) for p in row['parts']], [('камень поддержки', 'gasp', None)])
        _, _, problems = build(lines, plan=dict(KITS, goals=KITS['goals'] + [
            {'id': 'warrior', 'group': 'Навыки', 'kind': 'skill', 'use': 'after', 'title': 'Скелет-воин',
             'grantedBy': 'nothing', 'need': 'after'}]))
        self.assertEqual(problems, ['Цель «warrior»: нет цели «nothing» (grantedBy)'])

    def test_marked_later_item_does_not_close_what_is_worn(self):
        # Вещь следующего периода, отмеченная рукой заранее, закрывает только свою лесенку: самострел сейчас ищут
        # по-прежнему, а внутри своей линии лучшее закрывает промежуточное.
        _, view, _ = build(ACT1, [('sc-spirit', 2)], plan=KITS)
        weapon = tile(view, 'weapon')
        self.assertEqual((weapon['next']['id'], weapon['next']['urgency']), ('bow-1', 'due'))
        self.assertEqual([(g['id'], g['urgency']) for g in view['cards'][3]['goals'][:2]],
                         [('sc-any', 'closed'), ('sc-spirit', 'done')])


# Камень умения стоит в своём гнезде: новое умение старое не вытесняет, поэтому снять его — отдельное действие.
# Шаг «Снять» страница называет там же, где «Надеть»: карточка шага, «Дальше», полный маршрут, плитка и план умения.
# Камень поддержки со своим шагом «Снять» (раньше, чем у умения) — так же; с шагом умения — уходит вместе с ним.
DROPS = dict(KITS, goals=KITS['goals'] + [
    {'id': 'boost', 'group': 'Навыки', 'kind': 'support', 'until': 'vastiri', 'title': 'Ускорение',
     'for': 'grenade', 'need': 'clearfell'}])
DROP_MARKS = [('grenade', 2), ('multishot', 2), ('boost', 2), ('bow-1', 2)]


def build_off(lines, off, marks=DROP_MARKS, plan=DROPS):
    """Как build, но игрок нажал «Снять» (run.off) — после всех событий."""
    run, _, _ = build(lines, marks, plan=plan)
    run.off = {gid: 1e10 + i for i, gid in enumerate(off)}
    return run, core.derive(core.norm_plan(plan)[0], run, 0)


def skill_holder(view, gid):
    return next((r for r in view['holders'] if r['id'] == 'skill:' + gid), None)


class DropTest(unittest.TestCase):
    def test_page_names_the_step_a_skill_comes_off(self):
        _, view, problems = build(ACT1, DROP_MARKS, plan=DROPS)
        self.assertEqual(problems, [])
        # что снимают — у карточки своего шага; камень поддержки с шагом умения отдельно не назван
        self.assertEqual([[d['id'] for d in c['drop']] for c in view['cards']], [[], [], ['boost'], ['grenade'], [], []])
        # карточка шага знает, что на нём снимают и что из этого умение, а что камень поддержки
        self.assertEqual([[(d['title'], d['skill']) for d in c['drop']] for c in view['cards'][2:4]],
                         [[('Ускорение → Граната', False)], [('Граната', True)]])
        row = skill_holder(view, 'grenade')
        self.assertFalse(row['drop'])
        # в плане умения шаги «Снять» — ячейками в своих дорожках, впереди
        self.assertEqual([(t['id'], t['needName'], t['urgency']) for t in row['timeline'] if t.get('drop')],
                         [('boost', 'Окраины Вастири', 'seek'), ('grenade', 'Испытание Сехем', 'seek')])

    def test_skill_comes_off_on_its_step(self):
        _, view, _ = build(TRIAL, DROP_MARKS, plan=DROPS)
        self.assertEqual(view['step']['drop'],
                         [{'id': 'grenade', 'title': 'Граната', 'kind': 'умение', 'skill': True, 'have': True,
                           'done': False}])
        row = skill_holder(view, 'grenade')
        self.assertTrue(row['drop'])
        self.assertEqual(row['dropLate'], 0)
        # камень «Ускорение» со своим шагом «Снять» (Окраины Вастири) вставлен и не снят: он в гнезде и опаздывает
        # (их «да» 2026-12-14: состояние героя пишет игрок, а не план)
        self.assertEqual([(t['needName'], t['urgency']) for t in row['timeline'] if t.get('drop')],
                         [('Окраины Вастири', 'overdue'), ('Испытание Сехем', 'due')])
        self.assertEqual([(d['id'], d['late'], d['needName']) for d in view['dropLate']], [('boost', 1, 'Окраины Вастири')])
        # не взятое умение снимать нечего, а надевать на шаге «Снять» уже незачем: ни плашки «снять», ни опоздания —
        # ни у умения, ни у его уровня камня (их заметка 2026-11-23)
        _, view, _ = build(TRIAL, [('bow-1', 2)], plan=DROPS)
        self.assertEqual(view['step']['drop'], [])
        self.assertFalse({'grenade', 'gem5'} & {g['id'] for g in view['overdue']})
        self.assertEqual(goal(view, 'grenade')['urgency'] if goal(view, 'grenade') else 'expired', 'expired')
        # впереди шаг «Снять» по-прежнему виден как план: умение могут успеть взять
        _, view, _ = build(ACT2, [('bow-1', 2)], plan=DROPS)
        self.assertEqual([d['id'] for d in view['cards'][view['pos'] + 1]['drop']], ['grenade'])

    def test_one_step_skill_is_still_wanted_on_its_step(self):
        """Умение на один шаг — «Надеть» и «Снять» на одном: на этом шаге его ещё требуют."""
        plan = dict(DROPS, goals=DROPS['goals'] + [
            {'id': 'flash', 'group': 'Навыки', 'kind': 'skill', 'until': 'trial', 'title': 'Вспышка', 'need': 'trial'}])
        _, view, _ = build(TRIAL, [('bow-1', 2)], plan=plan)
        self.assertEqual([d['id'] for d in view['step']['drop']], [])
        self.assertIn(goal(view, 'flash')['urgency'], ('due', 'seek'))

    def test_taken_off_leaves_the_page_at_once(self):
        _, view = build_off(TRIAL, ['grenade'])
        # умение со своими частями ушло сразу: ни плитки, ни опоздания по уровню камня
        self.assertIsNone(skill_holder(view, 'grenade'))
        self.assertEqual([g['id'] for g in view['overdue']], ['bow-2'])
        self.assertEqual(view['step']['drop'][0]['done'], True)
        texts = [h['text'] for h in view['history']]
        self.assertIn('Граната — снято', texts)
        # в конце шага журнал его не повторяет; кто не нажал «Снять», того журнал называет по имени
        _, view = build_off(TRIAL + [ascend('23:30:00')], ['grenade'])
        self.assertIn('Снято: Самострел · не взято: Самострел лучше, 5 уровень камня → Граната',
                      [h['text'] for h in view['history']])
        # не нажал «Снять» — умение у героя осталось: плитка с «снять», опоздание, журнал не зовёт его снятым, а его
        # уровень камня — «не взятым» (их «да» 2026-12-14: раньше такое уходило со страницы молча)
        _, view, _ = build(TRIAL + [ascend('23:30:00')], DROP_MARKS, plan=DROPS)
        row = skill_holder(view, 'grenade')
        self.assertEqual((row['drop'], row['dropLate']), (True, 1))
        self.assertEqual([d['id'] for d in view['dropLate']], ['boost', 'grenade'])
        self.assertIn('Снято: Самострел · не взято: Самострел лучше', [h['text'] for h in view['history']])

    def test_off_counts_only_from_the_drop_step(self):
        # «Снять» на шаге, который страница приняла за текущий по ошибке: шаг раньше «Снять» умение остаётся в ходу
        _, view = build_off(ACT2, ['grenade'])
        row = skill_holder(view, 'grenade')
        self.assertIsNotNone(row)
        self.assertFalse(row['drop'])

    def test_support_comes_off_by_its_own_step(self):
        _, view, _ = build(ACT2, DROP_MARKS, plan=DROPS)
        self.assertEqual(view['step']['drop'], [{'id': 'boost', 'title': 'Ускорение → Граната', 'kind': 'камень поддержки',
                                                 'skill': False, 'have': True, 'done': False}])
        self.assertEqual(part(skill_holder(view, 'grenade'), 'boost')['drop'], 'boost')
        _, view = build_off(ACT2, ['boost'])
        row = skill_holder(view, 'grenade')
        # снятый камень гнездо не занимает; умение в ходу
        self.assertEqual([p['key'] for p in row['parts']], ['multishot', 'gem5'])
        self.assertIn('Граната: Ускорение — снято', [h['text'] for h in view['history']])
        # не снял — камень в гнезде и после своего шага, «снять» опаздывает (их «да» 2026-12-14); уровень камня, которого
        # нет, на шаге «Снять» умения уже не ждут
        _, view, _ = build(TRIAL, DROP_MARKS, plan=DROPS)
        row = skill_holder(view, 'grenade')
        self.assertEqual([p['key'] for p in row['parts']], ['multishot', 'boost'])
        self.assertEqual((part(row, 'boost')['drop'], part(row, 'boost')['dropLate']), ('boost', 1))
        self.assertNotIn('gem5', {g['id'] for g in view['overdue']})
        # нажал «Снять» на шаге позже — ушёл
        _, view = build_off(TRIAL, ['boost'])
        self.assertEqual([p['key'] for p in skill_holder(view, 'grenade')['parts']], ['multishot'])
        self.assertEqual(view['dropLate'], [])

    def test_lingering_skill_keeps_its_level_list_open(self):
        """Умение, которое план снял, а у героя оно есть, можно вести и не по плану: список уровней камня открыт, камни
        гнёзд — все (их слова 2026-12-14: «если игрок хочет продолжить не по плану … он не сможет выбрать уровень»)."""
        plan = dict(DROPS, goals=DROPS['goals'] + [
            {'id': 'gem7', 'group': 'Навыки', 'kind': 'gem', 'part': 'level', 'for': 'grenade', 'title': '7'}])
        _, view, _ = build(TRIAL + [ascend('23:30:00')], DROP_MARKS, plan=plan)
        row = skill_holder(view, 'grenade')
        self.assertEqual(row['dropLate'], 1)
        self.assertEqual([(x['id'], x['open']) for x in part(row, 'level')['rungs']], [('gem7', True)])
        # дальше план ничего от него не ждёт: ни опоздания по уровню, ни камня в «Опаздываю»
        self.assertFalse({'gem7', 'gem5'} & {g['id'] for g in view['overdue']})

    def test_skill_without_drop_step_is_not_named(self):
        _, view, _ = build(TRIAL + [ascend('23:30:00')], [('skeleton', 2)], plan=DROPS)
        self.assertEqual(view['step']['drop'], [])
        self.assertFalse(skill_holder(view, 'skeleton')['drop'])
        self.assertFalse([t for t in skill_holder(view, 'skeleton')['timeline'] if t.get('drop')])


# Гнёзда умения под камни поддержки (их пункты 3 и 4, 2026-12-14): два гнезда у любого камня, 3–5 — сферами
# златокузнеца (сколько открыто, говорит игрок) или уровнем героя (умение восхождения); камни гнезда — столбцом.
ORBS = {'by': 'orb', 'orbs': {'3': 'Малая сфера (Lesser Orb)', '4': 'Большая сфера (Greater Orb)', '5': 'Совершенная сфера (Perfect Orb)'},
        'icons': {'3': 'cur-orb1', '4': 'cur-orb2', '5': 'cur-orb3'}}
SOCKS = {
    'title': 'гнёзда',
    'slots': [],
    'steps': [
        {'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
        {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл'},
        {'id': 'vastiri', 'zone': 'G2_1', 'name': 'Окраины Вастири'},
    ],
    'goals': [
        {'id': 'pres', 'group': 'Навыки', 'kind': 'skill', 'title': 'Присутствие', 'need': 'clearfell',
         'persistent': True, 'sockets': ORBS},
        {'id': 'dur-1', 'group': 'Навыки', 'kind': 'support', 'for': 'pres', 'part': 'dur', 'title': 'Продление I',
         'need': 'clearfell', 'supLevel': 1},
        {'id': 'dur-2', 'group': 'Навыки', 'kind': 'support', 'for': 'pres', 'part': 'dur', 'title': 'Продление II',
         'need': 'vastiri', 'supLevel': 3},
        {'id': 'clar-1', 'group': 'Навыки', 'kind': 'support', 'for': 'pres', 'part': 'clar', 'title': 'Ясность I',
         'need': 'clearfell', 'supLevel': 1},
        {'id': 'clar-2', 'group': 'Навыки', 'kind': 'support', 'for': 'pres', 'part': 'clar', 'title': 'Ясность II',
         'need': 'vastiri', 'supLevel': 4},
        {'id': 'mast', 'group': 'Навыки', 'kind': 'support', 'for': 'pres', 'title': 'Мастерство', 'need': 'vastiri',
         'supLevel': 5},
        {'id': 'vit', 'group': 'Навыки', 'kind': 'support', 'for': 'pres', 'title': 'Живучесть', 'need': 'vastiri',
         'supLevel': 1},
        {'id': 'djinn', 'group': 'Навыки', 'kind': 'skill', 'title': 'Джинн', 'need': 'riverbank',
         'sockets': {'by': 'hero', 'at': {'3': 36, '4': 64, '5': 90}}},
    ],
}
SOCK_MARKS = [('pres', 2), ('dur-1', 2), ('clar-1', 2), ('djinn', 2)]


def build_socks(lines, marks=SOCK_MARKS, holes=None, plan=SOCKS):
    """Как build, но игрок сказал, сколько гнёзд открыто у камней (run.gem_sockets)."""
    run, _, _ = build(lines, marks, plan=plan)
    run.gem_sockets = dict(holes or {})
    return core.derive(core.norm_plan(plan)[0], run, 0)


def cols(row):
    """Гнёзда коротко: o — открыто, x — закрыто; номер гнезда; <, + — нажатие «гнезда нет» / «открыл»; сфера."""
    return [('o' if c['open'] else 'x') + str(c['n']) + {'close': '<', 'open': '+'}.get(c['click'], '')
            + ((':' + c['orb']['icon']) if c['orb'] else '') + ((':%s' % c['hero']) if c['hero'] else '')
            for c in row['socks']['cols']]


class SocketTest(unittest.TestCase):
    def test_two_sockets_by_default_the_rest_by_orbs(self):
        view = build_socks(ACT1)
        row = skill_holder(view, 'pres')
        self.assertEqual((row['socks']['n'], row['socks']['by'], row['socks']['line']), (2, 'orb', 2))
        self.assertEqual(cols(row), ['o1', 'o2', 'x3+:cur-orb1', 'x4+:cur-orb2', 'x5+:cur-orb3'])
        self.assertEqual(row['socks']['cols'][2]['orb']['name'], 'Малая сфера (Lesser Orb)')

    def test_player_says_how_many_sockets_are_open(self):
        row = skill_holder(build_socks(ACT1, holes={'pres': 4}), 'pres')
        # 3-е и 4-е открыты и пусты: нажатие — «гнезда нет»; первые два есть всегда — не нажимаются
        self.assertEqual(cols(row), ['o1', 'o2', 'o3<', 'o4<', 'x5+:cur-orb3'])
        self.assertEqual(row['socks']['line'], 4)
        # чужое число (не 2…5) и число у цели не из плана не читаются
        row = skill_holder(build_socks(ACT1, holes={'pres': 9, 'nope': 3}), 'pres')
        self.assertEqual(row['socks']['n'], 2)

    def test_more_gems_than_sockets_raise_the_count(self):
        row = skill_holder(build_socks(ACT1, SOCK_MARKS + [('mast', 2)]), 'pres')
        self.assertEqual((row['socks']['n'], row['socks']['line']), (3, 3))
        # гнездо с камнем «гнезда нет» не нажимается
        self.assertEqual(cols(row)[:3], ['o1', 'o2', 'o3'])

    def test_gem_out_of_plan_order_takes_a_free_socket(self):
        """Камень 4-го места плана вставлен в 3-е гнездо (камня 3-го места ещё нет): закрыто место без камня, граница
        не одна — черты нет."""
        row = skill_holder(build_socks(ACT1, SOCK_MARKS + [('vit', 2)], holes={'pres': 3}), 'pres')
        self.assertEqual(cols(row), ['o1', 'o2', 'x4+:cur-orb2', 'o3', 'x5+:cur-orb3'])
        self.assertIsNone(row['socks']['line'])

    def test_ascendancy_sockets_follow_hero_level(self):
        row = skill_holder(build_socks(ACT1), 'djinn')
        self.assertEqual((row['socks']['by'], row['socks']['n']), ('hero', 2))
        self.assertEqual(cols(row), ['o1', 'o2', 'x3:36', 'x4:64', 'x5:90'])
        # слово игрока у такого умения не читается: гнёзда открывает уровень героя
        row = skill_holder(build_socks(ACT1, holes={'djinn': 5}), 'djinn')
        self.assertEqual(row['socks']['n'], 2)
        lines = ACT1 + [lvl('20:30:00', n) for n in range(3, 41)]
        row = skill_holder(build_socks(lines), 'djinn')
        self.assertEqual(cols(row), ['o1', 'o2', 'o3:36', 'x4:64', 'x5:90'])

    def test_gems_of_a_socket_go_as_a_column(self):
        """Камни гнезда — столбцом: первый и его замены, у каждого — уровень камня и когда его ждёт план."""
        row = skill_holder(build_socks(ACT1), 'pres')
        clar = part(row, 'clar')
        self.assertEqual([(x['id'], x['urgency'], x['level'], x['act'], x['needName']) for x in clar['rungs']],
                         [('clar-1', 'done', 1, 'Акт 1', 'Клирфелл'), ('clar-2', 'early', 4, 'Акт 2', 'Окраины Вастири')])
        self.assertEqual(clar['have']['id'], 'clar-1')
        # «Ясность II» уже стоит в игре — раньше плана: гнездо на ней (стоит — верхняя отмеченная; прежняя ниже по месту
        # в столбце — бывшая, страница рисует её бледной)
        clar = part(skill_holder(build_socks(ACT1, SOCK_MARKS + [('clar-2', 2)]), 'pres'), 'clar')
        self.assertEqual(clar['have']['id'], 'clar-2')
        self.assertEqual([x['status'] for x in clar['rungs']], [2, 2])
        # без отметки прежней — она закрыта новой
        clar = part(skill_holder(build_socks(ACT1, [('pres', 2), ('clar-2', 2)]), 'pres'), 'clar')
        self.assertEqual([x['urgency'] for x in clar['rungs']], ['closed', 'done'])

    def test_persistent_skill_is_marked(self):
        view = build_socks(ACT1)
        self.assertEqual((skill_holder(view, 'pres')['persistent'], skill_holder(view, 'djinn')['persistent']), (True, False))


# Умение, взятое раньше плана: «Укус» план надевает на «Окраинах Вастири», а камень бывает и раньше. levels — предел уровня
# врагов по уровням камня, gemLevels — с какого уровня героя камень этого уровня носят.
EARLY = dict(SOCKS, gemLevels=[1, 2, 4, 40], goals=[
    {'id': 'strike', 'group': 'Навыки', 'kind': 'skill', 'title': 'Удар', 'need': 'riverbank', 'sockets': ORBS},
    {'id': 'skill-bite', 'group': 'Навыки', 'kind': 'skill', 'title': 'Укус', 'need': 'vastiri', 'gemFrom': 1, 'sockets': ORBS,
     'enemyCap': {'kind': 'curse', 'levels': [1, 1, 30, 0]}},
    {'id': 'venom-1', 'group': 'Навыки', 'kind': 'support', 'for': 'skill-bite', 'part': 'venom', 'title': 'Яд I', 'supLevel': 1},
    {'id': 'venom-2', 'group': 'Навыки', 'kind': 'support', 'for': 'skill-bite', 'part': 'venom', 'title': 'Яд II', 'supLevel': 4,
     'opens': 45},
    {'id': 'fast', 'group': 'Навыки', 'kind': 'support', 'for': 'skill-bite', 'title': 'Недуг', 'supLevel': 1},
    {'id': 'call', 'group': 'Навыки', 'kind': 'support', 'for': 'skill-bite', 'title': 'Зов', 'need': 'vastiri', 'supLevel': 1},
])


class TakenEarlyTest(unittest.TestCase):
    """Умение, которое игрок взял раньше шага «Надеть», — в ходу с этой минуты, как любое взятое (их заметка 2026-12-23:
    «умение не от оружия не имеет кнопок для создания дырок, вероятно когда беру раньше графика»)."""

    def state(self, marks, holes=None, lines=ACT1):
        view = build_socks(lines, marks, holes, plan=EARLY)
        # чего у героя нет — «позже», отдельно от того, что в ходу; взятого там не бывает
        self.assertFalse([r['id'] for st in view['stash'] for r in st['rows'] if r['base']['have']])
        return view, skill_holder(view, 'skill-bite')

    def test_skill_the_hero_does_not_have_waits_for_its_step(self):
        view, row = self.state([('strike', 2)])
        self.assertIsNone(row)
        row = holder(view, 'skill:skill-bite')
        self.assertEqual((row['stash'], row['socks'], row['caps'], row['state']), (True, None, [], 'early'))

    def test_skill_taken_before_its_step_has_sockets(self):
        view, row = self.state([('strike', 2), ('skill-bite', 2)])
        self.assertEqual((view['step']['id'], row['stash'], row['base']['have']['urgency']), ('clearfell', False, 'done'))
        self.assertEqual(cols(row), ['o1', 'o2', 'x3+:cur-orb1', 'x4+:cur-orb2', 'x5+:cur-orb3'])
        # сколько гнёзд открыто, говорит игрок; камней больше двух — гнёзд столько же
        self.assertEqual(cols(self.state([('skill-bite', 2)], {'skill-bite': 4})[1]), ['o1', 'o2', 'o3<', 'o4<', 'x5+:cur-orb3'])
        row = self.state([('skill-bite', 2), ('venom-1', 2), ('fast', 2), ('call', 2)])[1]
        self.assertEqual((row['socks']['n'], row['socks']['line'], cols(row)[2]), (3, 3, 'o3'))
        # порядок — плана, а не того, когда взяли
        self.assertEqual([r['id'] for r in view['holders'] if not r['slot']], ['skill:strike', 'skill:skill-bite'])

    def test_its_gems_are_in_play_with_it(self):
        row = self.state([('skill-bite', 2)])[1]
        # без своего срока камень поддержки нужен, как только он бывает; свой шаг «Вставить» остаётся за планом
        self.assertEqual([(x['id'], x['urgency']) for p in row['parts'] if p['key'] != 'level' for x in p['rungs']],
                         [('venom-1', 'seek'), ('venom-2', 'early'), ('fast', 'seek'), ('call', 'early')])
        # уровень камня растёт с героем: на 2-м уровне героя — до 2, на 4-м — до 3
        level = part(row, 'level')
        self.assertEqual((level['have']['title'], level['top']['title'], level['gap']), ('1', '2', 1))
        level = part(self.state([('skill-bite', 2)], lines=ACT1 + [lvl('20:12:00', 3), lvl('20:13:00', 4)])[1], 'level')
        self.assertEqual((level['have']['title'], level['top']['title'], level['gap']), ('1', '3', 2))
        # и предел уровня врагов считается: здесь враги 2 уровня, камень 1 уровня действует до 1-го
        self.assertEqual([(c['goal'], c['cap'], c['zone'], c['dead'], c['to']) for c in row['caps']], [('skill-bite', 1, 2, True, 3)])

    def test_its_own_step_changes_nothing(self):
        """Забег дошёл до шага «Надеть»: у взятого раньше ничего не прыгает — те же гнёзда, камни и уровень."""
        marks = [('strike', 2), ('skill-bite', 2), ('venom-1', 2)]
        before, after = (self.state(marks, {'skill-bite': 4}, lines)[1] for lines in (ACT1, ACT2))
        same = lambda row: (row['id'], cols(row), row['stash'], row['base']['have']['id'],  # noqa: E731
                            [(p['key'], p['have'] and p['have']['id']) for p in row['parts']], part(row, 'level')['top']['title'])
        self.assertEqual(same(before), same(after))

    def test_skill_put_back_waits_again(self):
        view, row = self.state([('skill-bite', 2), ('skill-bite', 0)])
        self.assertIsNone(row)
        self.assertEqual(holder(view, 'skill:skill-bite')['state'], 'early')

    def test_found_is_taken(self):
        """Карточка шага впереди отмечала умение «нашёл» (статус 1): это то же «взял» — и до своего шага, и на нём (там такое
        умение пропадало со страницы)."""
        for lines in (ACT1, ACT2):
            view, row = self.state([('skill-bite', 1), ('fast', 1)], lines=lines)
            self.assertEqual((row['base']['have']['id'], part(row, 'fast')['have']['id'], row['socks']['n']), ('skill-bite', 'fast', 2))
            # с умением пришёл и его первый уровень камня
            self.assertEqual(part(row, 'level')['have']['title'], '1')
        # и нажатие на карточке шага впереди теперь отмечает «взял»: «нашёл» у умений нет
        view, _ = self.state([])
        self.assertEqual([(g['id'], g['urgency'], g['find']) for g in view['cards'][2]['goals']],
                         [('skill-bite', 'early', False), ('call', 'early', False)])

    def test_skill_given_by_a_worn_item_is_in_play(self):
        """Умение, которое даёт предмет другой цели (grantedBy): предмет уже надет, а шаг умения впереди — оно в ходу. Предмет,
        который только отмечен «нашёл», ничего не даёт; цель слота — всегда предмет, как бы ни назвали её вид."""
        plan = dict(EARLY, slots=[{'id': 'weapon', 'name': 'Оружие'}], goals=[
            {'id': 'sceptre', 'slot': 'weapon', 'kind': 'skill', 'title': 'Скипетр', 'need': 'riverbank'},
            {'id': 'warrior', 'group': 'Навыки', 'kind': 'skill', 'title': 'Скелет-воин', 'grantedBy': 'sceptre',
             'need': 'vastiri', 'sockets': ORBS},
            {'id': 'gasp', 'group': 'Навыки', 'kind': 'support', 'for': 'warrior', 'title': 'Последний вздох', 'supLevel': 1}])
        for marks in ([], [('sceptre', 1)]):
            view = build_socks(ACT1, marks, plan=plan)
            self.assertEqual((skill_holder(view, 'warrior'), holder(view, 'skill:warrior')['state']), (None, 'early'))
        row = skill_holder(build_socks(ACT1, [('sceptre', 2)], plan=plan), 'warrior')
        self.assertEqual((row['base']['have']['id'], row['base']['have']['locked'], part(row, 'gasp')['next']['urgency']), ('warrior', True, 'seek'))
        self.assertEqual(cols(row), ['o1', 'o2', 'x3+:cur-orb1', 'x4+:cur-orb2', 'x5+:cur-orb3'])

    def test_skill_of_a_node_taken_early_is_in_play(self):
        """Умение узла восхождения (fromNode): узел уже взят, а шаг умения впереди — оно в ходу. Рукой его не отмечают."""
        plan = dict(KITS, goals=[
            {'id': 'sands', 'group': 'Навыки', 'kind': 'skill', 'title': 'Пески', 'need': 'next', 'fromNode': 'AscendancySorceress3Small1',
             'sockets': {'by': 'hero', 'at': {'3': 36, '4': 64, '5': 90}}}])
        view = build_socks(TRIAL, [('sands', 2)], plan=plan)
        self.assertEqual((skill_holder(view, 'sands'), holder(view, 'skill:sands')['state']), (None, 'early'))
        view = build_socks(TRIAL + [ascend('23:30:00')], [], plan=plan)
        row = skill_holder(view, 'sands')
        self.assertEqual((view['step']['id'], row['base']['have']['id'], cols(row)),
                         ('after', 'sands', ['o1', 'o2', 'x3:36', 'x4:64', 'x5:90']))


# Носители и части: в слоте лежит база и живут аффиксы, у умения — поддержка и уровень камня.
# У части есть уровни (тир аффикса, уровень камня) — лесенка целей с общим ключом part.
PARTS = {
    'title': 'части',
    'slots': [{'id': 'weapon', 'name': 'Оружие'}, {'id': 'boots', 'name': 'Сапоги'},
              {'id': 'helmet', 'name': 'Шлем'}],
    'steps': [
        {'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
        {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл'},
        {'id': 'vastiri', 'zone': 'G2_1', 'name': 'Окраины Вастири'},
    ],
    'goals': [
        {'id': 'sceptre', 'slot': 'weapon', 'title': 'Скипетр', 'need': 'clearfell'},
        {'id': 'spirit-1', 'slot': 'weapon', 'part': 'spirit', 'label': 'префикс · дух', 'title': '20–26%',
         'need': 'clearfell'},
        {'id': 'spirit-2', 'slot': 'weapon', 'part': 'spirit', 'title': '27–32%', 'opens': 8},
        {'id': 'minion-1', 'slot': 'weapon', 'part': 'minion', 'label': 'суффикс · приспешники', 'title': '+1',
         'need': 'riverbank'},
        {'id': 'minion-2', 'slot': 'weapon', 'part': 'minion', 'title': '+2', 'opens': 25},
        {'id': 'boots-any', 'slot': 'boots', 'title': 'любые', 'any': True, 'soft': True, 'need': 'clearfell'},
        {'id': 'speed-1', 'slot': 'boots', 'part': 'speed', 'label': 'префикс · скорость', 'title': '10%'},
        {'id': 'speed-2', 'slot': 'boots', 'part': 'speed', 'title': '15%', 'opens': 16},
        {'id': 'helmet-any', 'slot': 'helmet', 'title': 'любой', 'any': True, 'soft': True, 'need': 'clearfell'},
        {'id': 'sniper', 'group': 'Навыки', 'kind': 'skill', 'title': 'Снайпер', 'need': 'clearfell'},
        {'id': 'lvl-5', 'group': 'Навыки', 'kind': 'gem', 'part': 'level', 'for': 'sniper', 'title': '5',
         'need': 'clearfell'},
        {'id': 'lvl-6', 'group': 'Навыки', 'kind': 'gem', 'part': 'level', 'for': 'sniper', 'title': '6', 'opens': 18},
        {'id': 'multi', 'group': 'Навыки', 'kind': 'support', 'for': 'sniper', 'title': 'Залповый огонь',
         'need': 'vastiri'},
        {'id': 'gold', 'group': 'Ресурсы', 'kind': 'resource', 'title': 'Золото', 'need': 'vastiri'},
    ],
}
ALL_PARTS = [(g, 2) for g in ('sceptre', 'spirit-1', 'minion-1', 'boots-any', 'speed-1', 'helmet-any',
                               'sniper', 'lvl-5', 'multi')]


def holder(view, rid):
    rows = view['holders'] + [r for st in view['stash'] for r in st['rows']]
    return next(r for r in rows if r['id'] == rid)


def part(row, key):
    return next(p for p in row['parts'] if p['key'] == key)


def ids(lad):
    """Лесенка коротко: (что есть, что в рюкзаке, что ищут, что позже)."""
    return tuple(lad[k]['id'] if lad[k] else None for k in ('have', 'bag', 'next', 'later'))


class HolderTest(unittest.TestCase):
    def test_slot_holds_base_and_affixes(self):
        _, view, problems = build(ACT1, plan=PARTS)
        self.assertEqual(problems, [])
        self.assertEqual([r['id'] for r in view['holders']],
                         ['slot:weapon:', 'slot:boots:', 'slot:helmet:', 'skill:sniper'])
        weapon = holder(view, 'slot:weapon:')
        self.assertEqual((weapon['kind'], weapon['state'], weapon['simple']), ('оружие', 'overdue', False))
        self.assertEqual(ids(weapon['base']), (None, None, 'sceptre', None))
        # части слота — по первому сроку на маршруте (ladders.order): приспешники нужны к «Берегу реки», дух — к «Клирфеллу»
        self.assertEqual([(p['key'], p['label']) for p in weapon['parts']],
                         [('minion', 'суффикс · приспешники'), ('spirit', 'префикс · дух')])
        # у каждой части своя лесенка: что ищут сейчас и что будет позже
        spirit, minion = part(weapon, 'spirit'), part(weapon, 'minion')
        self.assertEqual(ids(spirit), (None, None, 'spirit-1', 'spirit-2'))
        # opens — уровень предмета; с редкого чудовища вещь на два уровня выше зоны
        self.assertEqual((spirit['next']['urgency'], spirit['later']['since']), ('due', 'с зоны 6'))
        self.assertEqual((minion['next']['urgency'], minion['later']['since']), ('overdue', 'с зоны 23'))
        # ступень называет свою часть и знает, что лежит в её слоте
        self.assertEqual((spirit['next']['fullTitle'], spirit['next']['holderName'], spirit['later']['label']),
                         ('префикс · дух: 20–26%', 'Скипетр', 'префикс · дух'))
        self.assertEqual(view['step']['goals'][0]['kind'], 'оружие')

    def test_item_picture_name_reaches_the_page(self):
        """Поле icon у вещи — имя её картинки: item-… (сама вещь) или type-… (силуэт типа)."""
        plan = dict(PARTS, goals=[dict(g, icon='item-rattling-sceptre') if g['id'] == 'sceptre' else g
                                  for g in PARTS['goals']])
        _, view, problems = build(ACT1, plan=plan)
        self.assertEqual(problems, [])
        self.assertEqual(holder(view, 'slot:weapon:')['base']['next']['icon'], 'item-rattling-sceptre')
        # у цели без поля картинки нет: страница сама возьмёт силуэт по слоту
        self.assertIsNone(part(holder(view, 'slot:weapon:'), 'spirit')['next']['icon'])
        # имя уходит в адрес картинки, поэтому всё прочее — ошибка в плане, и картинки нет
        for bad in ('../secret', 'sceptre', 'item-Скипетр', 7):
            plan = dict(PARTS, goals=[dict(g, icon=bad) if g['id'] == 'sceptre' else g for g in PARTS['goals']])
            _, view, problems = build(ACT1, plan=plan)
            self.assertEqual(problems, ['Цель «sceptre»: icon — имя картинки вида item-…, type-…, art-… или uniq-…'])
            self.assertIsNone(holder(view, 'slot:weapon:')['base']['next']['icon'])

    def test_item_rarity_is_a_goal_parameter(self):
        """Редкость, какой предмет подбирают, — параметр предмета слота, словами игры: Normal, Magic, Rare."""
        with_rarity = lambda gid, val: dict(PARTS, goals=[dict(g, rarity=val) if g['id'] == gid else g for g in PARTS['goals']])   # noqa: E731
        for ok in core.ITEM_RARITIES:
            self.assertEqual(build(ACT1, plan=with_rarity('sceptre', ok))[2], [])
        refused = ['Цель «%s»: rarity — редкость предмета слота: Normal, Magic или Rare']
        for bad in ('Unique', 'rare', 'жёлтый', 7, ''):
            self.assertEqual(build(ACT1, plan=with_rarity('sceptre', bad))[2], [refused[0] % 'sceptre'])
        # у цели по стату и у цели не слота редкости нет
        stat = next(g['id'] for g in PARTS['goals'] if g.get('slot') and g.get('part'))
        free = next(g['id'] for g in PARTS['goals'] if not g.get('slot'))
        for gid in (stat, free):
            self.assertEqual(build(ACT1, plan=with_rarity(gid, 'Rare'))[2], [refused[0] % gid])

    def test_soft_slot_stays_calm(self):
        _, view, _ = build(ACT1, plan=PARTS)
        boots = holder(view, 'slot:boots:')
        # «надеть что угодно» жёлтым не горит, а аффикс без срока просто ищут
        self.assertEqual((boots['state'], boots['simple']), ('seek', False))
        self.assertEqual(ids(part(boots, 'speed')), (None, None, 'speed-1', 'speed-2'))
        helmet = holder(view, 'slot:helmet:')
        self.assertEqual((helmet['state'], helmet['simple'], helmet['parts']), ('seek', True, []))

    def test_skill_holds_supports_and_gem_level(self):
        _, view, _ = build(ACT1, plan=PARTS)
        sniper = holder(view, 'skill:sniper')
        self.assertEqual((sniper['kind'], sniper['state']), ('умение', 'due'))
        self.assertEqual(ids(sniper['base']), (None, None, 'sniper', None))
        level, support = part(sniper, 'level'), part(sniper, 'multi')
        self.assertEqual((level['label'], ids(level)), ('уровень камня', (None, None, 'lvl-5', 'lvl-6')))
        self.assertEqual(level['next']['fullTitle'], 'уровень камня: 5 → Снайпер')
        # камень поддержки вставляют на его шаге («Окраины Вастири»): раньше план его не ждёт — «позже»
        self.assertEqual((support['label'], support['single'], ids(support)),
                         ('камень поддержки', True, (None, None, None, 'multi')))
        self.assertEqual((support['later']['fullTitle'], support['later']['since']), ('Залповый огонь → Снайпер', None))

    def test_ladders_do_not_close_each_other(self):
        _, view, _ = build(ACT1, [('sceptre', 2), ('minion-1', 2)], plan=PARTS)
        weapon = holder(view, 'slot:weapon:')
        self.assertEqual(ids(weapon['base']), ('sceptre', None, None, None))
        self.assertEqual(ids(part(weapon, 'minion')), ('minion-1', None, None, 'minion-2'))
        # суффикс есть, а префикс всё ещё ищут
        self.assertEqual(ids(part(weapon, 'spirit')), (None, None, 'spirit-1', 'spirit-2'))
        self.assertEqual(weapon['state'], 'due')
        self.assertEqual(view['history'][0]['text'], 'Оружие: суффикс · приспешники: +1 — есть')
        # внутри лесенки ступень повыше закрывает нижнюю
        _, view, _ = build(ACT2, [('sceptre', 2), ('spirit-2', 2)], plan=PARTS)
        spirit = part(holder(view, 'slot:weapon:'), 'spirit')
        self.assertEqual(ids(spirit), ('spirit-2', None, None, None))
        self.assertEqual(goal(view, 'spirit-2')['urgency'], 'done')
        due = next(g for g in view['cards'][1]['goals'] if g['id'] == 'spirit-1')
        self.assertEqual(due['urgency'], 'closed')
        # уровень камня — такая же лесенка
        _, view, _ = build(ACT2 + zone('22:30:00', 18, 'G2_8', 'Глубже'), [('sniper', 2), ('lvl-6', 2)], plan=PARTS)
        self.assertEqual(ids(part(holder(view, 'skill:sniper'), 'level')), ('lvl-6', None, None, None))
        # в журнале часть умения называет и умение, и себя
        self.assertEqual(view['history'][0]['text'], 'Снайпер: уровень камня: 6 — есть')
        _, view, _ = build(ACT1, [('multi', 2)], plan=PARTS)
        self.assertEqual(view['history'][0]['text'], 'Снайпер: Залповый огонь — взято')

    def test_state_shows_the_gap_to_the_current_best_tier(self):
        # В состоянии забега сверяют не со следующей ступенью, а с актуальной — лучшей из доступных
        # сейчас: разрыв показывает, где просадка. Следующая ступень («хотя бы на одну выше») — в плане сверху.
        tiers = [('+10–19', 0), ('+20–29', 6), ('+30–39', 16), ('+40–59', 24)]
        goals = [{'id': 'body-any', 'slot': 'weapon', 'title': 'любой', 'any': True, 'soft': True}]
        goals += [dict({'id': 'life-%d' % n, 'slot': 'weapon', 'part': 'life', 'title': t},
                       **({'opens': o} if o else {}), **({'label': 'здоровье'} if n == 1 else {}))
                  for n, (t, o) in enumerate(tiers, 1)]
        plan = dict(PARTS, goals=goals)
        _, view, _ = build(ACT2, plan=plan)                      # дошли до зоны 16
        life = part(holder(view, 'slot:weapon:'), 'life')
        self.assertEqual((life['have'], life['top']['level'], life['gap']), (None, '+30–39', 3))
        _, view, _ = build(ACT2, [('life-1', 2)], plan=plan)
        life = part(holder(view, 'slot:weapon:'), 'life')
        self.assertEqual((life['have']['level'], life['top']['level'], life['gap'], life['next']['level']),
                         ('+10–19', '+30–39', 2, '+20–29'))
        _, view, _ = build(ACT2, [('life-1', 2), ('life-2', 2), ('life-3', 2)], plan=plan)
        life = part(holder(view, 'slot:weapon:'), 'life')
        # в ногу с зоной: разрыва нет, следующая ступень откроется позже
        self.assertEqual((life['have']['level'], life['gap'], life['next'], life['later']['level']),
                         ('+30–39', 0, None, '+40–59'))
        _, view, _ = build(ACT1, plan=plan)                      # зона 2: актуальна только первая ступень
        self.assertEqual(part(holder(view, 'slot:weapon:'), 'life')['gap'], 1)

    def test_stat_goal_marks_itself_by_the_remembered_item(self):
        """Цель по стату («на оружии уровень умений приспешников от +1 к такому-то шагу») отмечается
        сама — по вещи, которую игрок запомнил надетой в слоте: стата хватает — сделана, нет — горит.
        Пока вещь в слоте не запомнена, цель отмечают рукой, как любую другую. Каталога у плана здесь нет — имени стата
        программа не знает, строка цели — её значение."""
        goals = [{'id': 'any', 'slot': 'weapon', 'title': 'любое', 'any': True, 'soft': True},
                 {'id': 'minion', 'slot': 'weapon', 'part': 'minion',
                  'stat': 'minion_level', 'min': 1, 'title': 'от +1', 'need': 'riverbank'}]
        steps = [{'id': s['id'], 'zone': s['zone'], 'name': s['name']} for s in PARTS['steps']]
        plan = dict(PARTS, steps=steps, goals=goals)

        def state(gear=None, marks=()):
            run, view, problems = build(ACT2, marks, plan=plan)
            self.assertEqual(problems, [])
            if gear is not None:
                run.gear = gear
                view = core.derive(core.norm_plan(plan)[0], run, 0)
            row = holder(view, 'slot:weapon:')
            p = part(row, 'minion')
            g = p['have'] or p['next']
            return (g['urgency'], g['locked'], g['auto'], g['fullTitle'], row['state'], p['stat'])

        name = 'от +1'
        # вещь не запомнена: цель горит, отметить её можно рукой
        self.assertEqual(state(), ('overdue', False, True, name, 'overdue', 'minion_level'))
        self.assertEqual(state(marks=[('minion', 2)])[:2], ('done', False))
        # вещь запомнена: решает она — отметка рукой не в счёт, и снять её нажатием нельзя
        self.assertEqual(state({'weapon/': {'minion_level': 2}})[:2], ('done', True))
        self.assertEqual(state({'weapon/': {'spirit': 120}}, marks=[('minion', 2)])[:2], ('overdue', True))
        # вещь другого слота цели не касается
        self.assertEqual(state({'helmet/': {'minion_level': 2}})[:2], ('overdue', False))
        # запись без слота, без числа или с неизвестным статом — замечание к плану
        cat = {'stats': {'stats': {'minion_level': {}}}}
        bad = [dict(goals[1], id='a', slot=None), dict(goals[1], id='b', min='много'), dict(goals[1], id='c', stat='nope')]
        problems = core.norm_plan(dict(plan, goals=goals + bad), cat)[1]
        self.assertEqual(problems, ['Цель «a»: цели по стату нужны слот (slot) и имя части (part)',
                                    'Цель «b»: min — число, меньше которого стата быть не должно',
                                    'Цель «c»: стата «nope» нет в таблице статов данных игры'])

    def test_stat_goal_is_named_by_the_game(self):
        """Цель по стату называется так, как стат называет игра, — «уровень умений приспешников: от +1», а не голое «от 1»
        (их вторая рука, 2026-12-06). Своей подписи и своего значения у цели нет (решение автора программы 2026-12-19):
        записанные в файле раньше («приспешники шлема», «хотя бы 2») программа не читает — значение идёт за числом цели.
        Число — в виде игры: уровень умений приспешников игра пишет со знаком («+1 к уровню…»), и «сейчас» — тоже;
        энергощит — число самой вещи, урон союзников — «увеличенный на 75%»: без знака."""
        cat = {'stats': {'stats': {'minion_level': {'ids': ['minion_skill_gem_level_+']},
                                   'es': {'ids': ['base_maximum_energy_shield'], 'prop': 'energy_shield'},
                                   'ally_damage': {'ids': ['allies_in_presence_damage_+%'], 'unit': '%'}}},
               'mods': {'m': {'lines': ['minion_skill_gem_level_+'], 'fmt': ['+#']},
                        'e': {'lines': ['base_maximum_energy_shield'], 'fmt': ['+#']},
                        'a': {'lines': ['allies_in_presence_damage_+%'], 'fmt': ['#%']}},
               'lang': {'ru': {'statNames': {'minion_level': ['Уровень умений приспешников', 'Приспешники'],
                                             'es': ['Энергетический щит', 'Энергощит'],
                                             'ally_damage': ['Урон союзников в присутствии', 'Урон в присутствии']}}}}
        goals = [{'id': 'any', 'slot': 'weapon', 'title': 'любое', 'any': True, 'soft': True},
                 {'id': 'm1', 'slot': 'weapon', 'part': 'minion', 'stat': 'minion_level', 'min': 1, 'title': 'от 1',
                  'need': 'riverbank'},
                 {'id': 'm2', 'slot': 'weapon', 'part': 'minion', 'stat': 'minion_level', 'min': 2, 'title': 'от 2',
                  'need': 'vastiri'},
                 {'id': 'es', 'slot': 'weapon', 'part': 'es', 'stat': 'es', 'min': 200, 'title': 'от 200', 'need': 'riverbank'},
                 {'id': 'ally', 'slot': 'weapon', 'part': 'ally', 'stat': 'ally_damage', 'min': 75, 'title': 'от 75%',
                  'need': 'riverbank'},
                 {'id': 'h1', 'slot': 'helmet', 'part': 'minion', 'label': 'приспешники шлема', 'stat': 'minion_level',
                  'min': 1, 'title': 'от +1', 'need': 'riverbank'},
                 {'id': 'h2', 'slot': 'helmet', 'part': 'minion', 'stat': 'minion_level', 'min': 2, 'title': 'хотя бы 2',
                  'need': 'vastiri'}]
        steps = [{'id': s['id'], 'zone': s['zone'], 'name': s['name']} for s in PARTS['steps']]
        plan = dict(PARTS, steps=steps, goals=goals)
        norm, problems = core.norm_plan(plan, cat)
        self.assertEqual(problems, [])
        run, _, _ = build(ACT2, plan=plan)
        run.gear = {'weapon/': {'minion_level': 1}}
        view = core.derive(norm, run, 0)
        names = {g['id']: (g['fullTitle'], g['now']) for g in (goal(view, x) for x in ('m1', 'm2', 'es', 'ally', 'h1', 'h2'))}
        self.assertEqual(names, {'m1': ('уровень умений приспешников: от +1', '+1'),     # сделана: «сейчас» прячет страница
                                 'm2': ('уровень умений приспешников: от +2', '+1'),
                                 'es': ('энергетический щит: от 200', ''),
                                 'ally': ('урон союзников в присутствии: от 75%', ''),
                                 'h1': ('уровень умений приспешников: от +1', None),
                                 'h2': ('уровень умений приспешников: от +2', None)})
        # без каталога — как раньше: имени стата программа не знает, значение — как записано
        bare = core.derive(core.norm_plan(plan)[0], run, 0)
        self.assertEqual(goal(bare, 'm2')['fullTitle'], 'от 2')
        # в файле плана ничего не меняется: значение «от 1» в виде игры и цель без подписи — только в плане, с которым
        # работает программа
        self.assertEqual([g['title'] for g in goals[1:3]] + [goals[5]['label'], goals[6]['title']],
                         ['от 1', 'от 2', 'приспешники шлема', 'хотя бы 2'])

    def test_second_rung_of_a_stat_goal_is_what_the_plan_wants_now(self):
        """У цели по стату бывает ступень повыше («от +3» к картам). Вещь с +1 закрывает первую, вторая
        остаётся искомой со своим сроком; вещь с +3 закрывает обе. Строке цели на странице нужна ступень,
        которую план требует сейчас (plan): её полное название и что ей мешает. Каталога у плана здесь нет — строка
        ступени — её значение."""
        goals = [{'id': 'any', 'slot': 'weapon', 'title': 'любое', 'any': True, 'soft': True},
                 {'id': 'minion', 'slot': 'weapon', 'part': 'minion',
                  'stat': 'minion_level', 'min': 1, 'title': 'от +1', 'need': 'riverbank'},
                 {'id': 'minion-3', 'slot': 'weapon', 'part': 'minion', 'stat': 'minion_level', 'min': 3,
                  'title': 'от +3', 'need': 'vastiri'}]
        steps = [{'id': s['id'], 'zone': s['zone'], 'name': s['name']} for s in PARTS['steps']]
        plan = dict(PARTS, steps=steps, goals=goals)

        def state(gear):
            run, view, problems = build(ACT2, plan=plan)
            self.assertEqual(problems, [])
            run.gear = gear
            view = core.derive(core.norm_plan(plan)[0], run, 0)
            row = holder(view, 'slot:weapon:')
            p = part(row, 'minion')
            want = p['plan'] or {}
            return ((p['have'] or {}).get('fullTitle'), (p['next'] or {}).get('fullTitle'),
                    (p['next'] or {}).get('urgency'), row['state'],
                    (want.get('fullTitle'), want.get('urgency'), want.get('fact')))

        low, high = 'от +1', 'от +3'
        how = (None,)
        # на вещи +1: первая ступень есть, вторая — к этому шагу
        self.assertEqual(state({'weapon/': {'minion_level': 1}}), (low, high, 'due', 'due', (high, 'due') + how))
        # на вещи +3: обе ступени закрыты, у части искать нечего (строка слота ждёт только свою базу)
        self.assertEqual(state({'weapon/': {'minion_level': 3}}), (high, None, None, 'seek', (None,) * 3))
        # на вещи стата нет: первая ступень опаздывает, а требует план уже вторую — с той же срочностью
        self.assertEqual(state({'weapon/': {}}), (None, low, 'overdue', 'overdue', (high, 'overdue') + how))

    def test_how_late_a_holder_is(self):
        # Каждая строка носителя знает долю своей лесенки (надетая ступень из тех, что уже бывают);
        # строка, чьи ступени ещё не бывают, пуста. Опоздание цели со сроком считается в шагах.
        goals = [{'id': 'any', 'slot': 'weapon', 'title': 'любой', 'any': True, 'soft': True},
                 {'id': 'a-1', 'slot': 'weapon', 'part': 'a', 'label': 'суффикс · главное', 'title': '+1',
                  'need': 'riverbank'},
                 {'id': 'a-2', 'slot': 'weapon', 'part': 'a', 'title': '+2'},
                 {'id': 'b-1', 'slot': 'weapon', 'part': 'b', 'label': 'префикс · второе', 'title': '10'},
                 {'id': 'b-2', 'slot': 'weapon', 'part': 'b', 'title': '20'},
                 {'id': 'b-3', 'slot': 'weapon', 'part': 'b', 'title': '30', 'opens': 40},
                 {'id': 'c-1', 'slot': 'weapon', 'part': 'c', 'label': 'префикс · третье', 'title': '5', 'opens': 40}]
        steps = [{'id': s['id'], 'zone': s['zone'], 'name': s['name']} for s in PARTS['steps']]
        plan = dict(PARTS, steps=steps, goals=goals)
        _, view, problems = build(ACT2, [('b-1', 2)], plan=plan)   # третий шаг, зона 16
        self.assertEqual(problems, [])
        row = holder(view, 'slot:weapon:')
        a, b, c = (part(row, k) for k in 'abc')
        # главное: 0 из 2; второе: 1 из 2 (третья ступень ещё не бывает); третье: не бывает вовсе
        self.assertEqual([(p['haveN'], p['topN']) for p in (a, b, c)], [(0, 2), (1, 2), (0, 0)])
        # срок главной строки был на первом шаге, сейчас третий: опоздание — два шага
        self.assertEqual((a['next']['urgency'], a['next']['late'], row['late']), ('overdue', 2, 2))
        _, view, _ = build(ACT2, [('a-2', 2), ('b-2', 2)], plan=plan)
        self.assertEqual(holder(view, 'slot:weapon:')['late'], 0)

    def test_tier_can_drop_two_levels_above_the_zone(self):
        # Тир бывает с такого-то уровня ПРЕДМЕТА (opens), а вещь с редкого чудовища или босса на два
        # уровня выше зоны: в зоне 16 уже падает тир, который бывает с 18-го, — он и есть актуальный.
        tiers = [('+10–19', 0), ('+20–29', 17), ('+30–39', 18), ('+40–59', 19)]
        goals = [{'id': 'any', 'slot': 'weapon', 'title': 'любой', 'any': True, 'soft': True}]
        goals += [dict({'id': 'life-%d' % n, 'slot': 'weapon', 'part': 'life', 'title': t, 'tier': 5 - n},
                       **({'opens': o} if o else {}), **({'label': 'префикс · здоровье'} if n == 1 else {}))
                  for n, (t, o) in enumerate(tiers, 1)]
        _, view, _ = build(ACT2, plan=dict(PARTS, goals=goals))                    # дошли до зоны 16
        life = part(holder(view, 'slot:weapon:'), 'life')
        self.assertEqual((life['top']['id'], life['topN'], life['later']['id'], life['later']['since']),
                         ('life-3', 3, 'life-4', 'с зоны 17'))

    def test_goals_know_their_act(self):
        # Уровень и награды на странице сворачиваются по актам, поэтому цель знает акт шага, к которому
        # нужна. Шаг по событию своей зоны не имеет и стоит в акте предыдущего. Акт текущего шага
        # отдаётся отдельно: его список раскрыт.
        steps = [{'id': s['id'], 'zone': s['zone'], 'name': s['name']} for s in PARTS['steps']]
        steps.append({'id': 'after', 'event': 'ascend', 'name': 'После вознесения'})
        goals = [{'id': 'r1', 'group': 'Награды', 'title': 'Награда 1', 'need': 'clearfell'},
                 {'id': 'r2', 'group': 'Награды', 'title': 'Награда 2', 'need': 'after'},
                 {'id': 'r3', 'group': 'Награды', 'title': 'Без шага'}]
        _, view, problems = build(ACT2, plan=dict(PARTS, steps=steps, goals=goals))
        self.assertEqual(problems, [])
        got = {g['id']: g['act'] for grp in view['checks'] for g in grp['goals']}
        self.assertEqual(got, {'r1': 'Акт 1', 'r2': 'Акт 2', 'r3': None})
        self.assertEqual(view['act'], 'Акт 2')

    def test_skills_keep_the_order_of_the_plan(self):
        # Встроенное умение стоит наверху, даже если его берут позже камней: порядок умений — порядок
        # плана, а не шагов, к которым они нужны. До своего шага умение — в запасе (серое, «позже»): план его
        # там ещё не ждёт; с шага — среди умений, на своём месте по плану.
        steps = [{'id': s['id'], 'zone': s['zone'], 'name': s['name']} for s in PARTS['steps']]
        goals = [{'id': 'djinn', 'group': 'Навыки', 'kind': 'skill', 'title': 'Джинн', 'need': 'vastiri'},
                 {'id': 'sniper', 'group': 'Навыки', 'kind': 'skill', 'title': 'Снайпер', 'need': 'clearfell'}]
        _, view, problems = build(ACT1, plan=dict(PARTS, steps=steps, goals=goals))
        self.assertEqual(problems, [])
        self.assertEqual([r['id'] for r in view['holders'] if not r['slot']], ['skill:sniper'])
        self.assertEqual([r['id'] for st in view['stash'] for r in st['rows']], ['skill:djinn'])
        _, view, _ = build(ACT2, plan=dict(PARTS, steps=steps, goals=goals))
        self.assertEqual([r['id'] for r in view['holders'] if not r['slot']], ['skill:djinn', 'skill:sniper'])

    def test_skill_starts_on_its_own_step(self):
        # Автор называет у умения два шага: не позже какого получить (на нём умение берут и начинают использовать) и
        # после какого снять. Начало использования — не его поле: прежние use, from и hero у умения и его камней
        # поддержки не читаются. Камень поддержки ждут с его собственного шага, а снимают вместе с умением.
        steps = [{'id': s['id'], 'zone': s['zone'], 'name': s['name']} for s in PARTS['steps']]
        goals = [{'id': 'bomb', 'group': 'Навыки', 'kind': 'skill', 'title': 'Бомба', 'use': 'riverbank',
                  'from': 'riverbank', 'hero': 1, 'need': 'vastiri', 'until': 'vastiri'},
                 {'id': 'boost', 'group': 'Навыки', 'kind': 'support', 'for': 'bomb', 'title': 'Усиление',
                  'use': 'riverbank', 'from': 'riverbank', 'hero': 60, 'need': 'vastiri'},
                 {'id': 'bomb-5', 'group': 'Навыки', 'kind': 'gem', 'part': 'level', 'for': 'bomb', 'title': '5',
                  'use': 'riverbank', 'hero': 14, 'need': 'vastiri'}]
        raw = dict(PARTS, steps=steps, goals=goals)
        plan, problems = core.norm_plan(raw)
        self.assertEqual(problems, [])
        fields = lambda gid: {k: next(g for g in plan['goals'] if g['id'] == gid).get(k) for k in ('use', 'from', 'hero', 'until')}   # noqa: E731
        self.assertEqual(fields('bomb'), {'use': 'vastiri', 'from': None, 'hero': None, 'until': 'vastiri'})
        self.assertEqual(fields('boost'), {'use': 'vastiri', 'from': None, 'hero': None, 'until': 'vastiri'})
        # уровень героя у уровня камня — требование игры к камню этого уровня, его не трогают
        self.assertEqual(fields('bomb-5'), {'use': 'vastiri', 'from': None, 'hero': 14, 'until': 'vastiri'})
        self.assertEqual((goals[0]['use'], goals[1]['from']), ('riverbank', 'riverbank'))     # исходные записи не меняются
        # на «Клирфелле» умение и камень поддержки — «позже»: план их ещё не ждёт, но взять раньше можно
        _, view, _ = build(ACT1, plan=raw)
        self.assertEqual([(goal(view, x)['urgency'], goal(view, x)['since']) for x in ('bomb', 'boost')],
                         [('early', None), ('early', None)])
        _, view, _ = build(ACT1, [('bomb', 2), ('boost', 2)], plan=raw)
        self.assertEqual([goal(view, x)['urgency'] for x in ('bomb', 'boost')], ['done', 'done'])
        # на своём шаге — к концу шага
        _, view, _ = build(ACT2, plan=raw)
        self.assertEqual([goal(view, x)['urgency'] for x in ('bomb', 'boost')], ['due', 'due'])

    def test_support_gem_is_replaced_in_its_place(self):
        # Камень поддержки в одном месте со временем меняют (Область I, с такого-то шага — II), как базу
        # в слоте: до шага стоит первый, с шага нужен второй. Обе цели — одна часть умения (общий part).
        goals = PARTS['goals'] + [
            {'id': 'area-1', 'group': 'Навыки', 'kind': 'support', 'part': 'area', 'for': 'sniper',
             'title': 'Область I', 'need': 'clearfell'},
            {'id': 'area-2', 'group': 'Навыки', 'kind': 'support', 'part': 'area', 'for': 'sniper',
             'title': 'Область II', 'from': 'vastiri', 'need': 'vastiri'}]
        plan = dict(PARTS, goals=goals)
        _, view, problems = build(ACT1, [('sniper', 2), ('area-1', 2)], plan=plan)
        self.assertEqual(problems, [])
        area = part(holder(view, 'skill:sniper'), 'area')
        # до своего шага второй камень — «позже»: в месте стоит первый, менять ещё не просят
        self.assertEqual((area['label'], area['single'], ids(area)),
                         ('камень поддержки', False, ('area-1', None, None, 'area-2')))
        # план места виден заранее: какой камень дальше и к какому шагу — его можно вставить с опережением
        self.assertEqual({k: area['plan'][k] for k in ('id', 'urgency', 'act', 'needName')},
                         {'id': 'area-2', 'urgency': 'early', 'act': 'Акт 2', 'needName': 'Окраины Вастири'})
        _, view, _ = build(ACT2, [('sniper', 2), ('area-1', 2)], plan=plan)
        area = part(holder(view, 'skill:sniper'), 'area')
        self.assertEqual((ids(area), area['next']['urgency']), (('area-1', None, 'area-2', None), 'due'))
        self.assertEqual(area['next']['fullTitle'], 'камень поддержки: Область II → Снайпер')
        self.assertEqual((area['plan']['id'], area['plan']['urgency']), ('area-2', 'due'))
        # план умения целиком — действия по порядку шагов: что, чего касается и на каком шаге
        line = [(t['id'], t['where'], t['act'], t['needName'], t['urgency'])
                for t in holder(view, 'skill:sniper')['timeline']]
        self.assertEqual(line[0], ('sniper', 'умение', 'Акт 1', 'Клирфелл', 'done'))
        # гнёзда — в порядке плана (ladders.order): «Залповый огонь» записан раньше — гнездо 1, «Область» — гнездо 2, хотя
        # «Область I» нужна раньше (к «Клирфеллу»): срок камня на номер гнезда не влияет (их решение 2026-12-15)
        self.assertEqual([t for t in line if t[0].startswith('area')],
                         [('area-1', 'гнездо 2', 'Акт 1', 'Клирфелл', 'done'),
                          ('area-2', 'гнездо 2', 'Акт 2', 'Окраины Вастири', 'due')])
        # дорожки таблицы плана: база первой, дальше части по порядку (уровень, гнёзда)
        lanes = {t['id']: (t['lane'], t['isBase']) for t in holder(view, 'skill:sniper')['timeline']}
        self.assertEqual((lanes['sniper'], lanes['area-1'], lanes['area-2'], lanes['multi']),
                         ((0, True), (3, False), (3, False), (2, False)))
        # по порядку шагов, а внутри шага — как записано в плане
        self.assertEqual([t[3] for t in line], sorted([t[3] for t in line], key=['Клирфелл', 'Окраины Вастири'].index))
        # заменили — в месте второй, первый закрыт, плана дальше нет
        _, view, _ = build(ACT2, [('sniper', 2), ('area-1', 2), ('area-2', 2)], plan=plan)
        self.assertEqual(ids(part(holder(view, 'skill:sniper'), 'area')), ('area-2', None, None, None))
        self.assertIsNone(part(holder(view, 'skill:sniper'), 'area')['plan'])
        self.assertEqual([t['urgency'] for t in holder(view, 'skill:sniper')['timeline'] if t['id'].startswith('area')],
                         ['done', 'done'])
        # обычная поддержка рядом остаётся отдельной частью — в порядке плана: она записана раньше гнезда «Области»
        self.assertEqual([p['key'] for p in holder(view, 'skill:sniper')['parts']], ['level', 'multi', 'area'])

    def test_town_named_in_the_plan_is_a_step(self):
        # Город шагом не бывает — кроме того, который план сам назвал шагом: «Выход на карты» наступает
        # со входом в убежище. Боевой зоной оно не становится; ушли на карту, которой в плане нет, —
        # шаг позади, и его цели опаздывают.
        steps = [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
                 {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл'},
                 {'id': 'maps', 'zone': 'G_Endgame_Town', 'name': 'Выход на карты'}]
        goals = [{'id': 'hero-65', 'group': 'Уровень', 'title': '65 уровень героя', 'reach': 65, 'need': 'maps'}]
        plan = dict(PLAN, steps=steps, goals=goals)
        town = ACT1 + zone('21:00:00', 15, 'G1_town', 'Лагерь Клирфелл')
        _, view, problems = build(town, plan=plan)
        self.assertEqual((problems, view['step']['id']), ([], 'clearfell'))   # обычный город шаг не двигает
        hub = town + zone('21:10:00', 65, 'G_Endgame_Town', 'Убежище в зиккурате')
        _, view, _ = build(hub, plan=plan)
        self.assertEqual((view['step']['id'], view['onStep'], view['beyond'], view['act']),
                         ('maps', True, False, 'Карты'))
        self.assertEqual(goal(view, 'hero-65')['urgency'], 'due')
        # в другой город и обратно — шаг тот же
        _, view, _ = build(hub + zone('21:12:00', 15, 'G1_town', 'Лагерь Клирфелл'), plan=plan)
        self.assertEqual((view['step']['id'], view['onStep']), ('maps', True))
        # первая карта: зоны в плане нет — шаг позади, уровень не набран — опаздываю
        _, view, _ = build(hub + zone('21:20:00', 65, 'MapAugury', 'Карта'), plan=plan)
        self.assertEqual((view['step']['id'], view['onStep'], view['beyond']), ('maps', False, True))
        self.assertEqual(goal(view, 'hero-65')['urgency'], 'overdue')
        # Этапы карт — шаги по уровню зон (у карт нет постоянных кодов): первая карта открывает
        # «Карты 1–5», первая зона 70-го уровня — следующий этап. Этап длится, пока не откроется
        # следующий: другая карта и город между картами его не меняют, карта пониже назад не возвращает.
        # опыт: герой 2-го уровня на карте 65-го — 1%, карта выше героя: красная, рамка красная; на картах пометки «вне
        # плана» нет (тир выше — правило игры, не плана), без таблицы тиров — одно число; с ней — T1 → T2, тоже красная
        x = view['xp']
        self.assertEqual((x['maps'], x['here'], x['next'], x['off'], x['mark']['here'], x['frame']),
                         (True, 1, None, False, 'bad', 'red'))
        x = build(hub + zone('21:20:00', 65, 'MapAugury', 'Карта'), plan=plan, tiers={65: 1, 66: 2})[1]['xp']
        self.assertEqual((x['tier'], x['next']['tier'], x['mark']['next'], x['frame']), (1, 2, 'bad', 'red'))
        staged = dict(plan, steps=steps + [{'id': 'maps-65', 'level': 65, 'name': 'Карты 1–5'},
                                             {'id': 'maps-70', 'level': 70, 'name': 'Карты 6–10'}])
        first = hub + zone('21:20:00', 66, 'MapAugury', 'Карта')
        _, view, problems = build(first, plan=staged)
        self.assertEqual((problems, view['step']['id'], view['onStep'], view['beyond'], view['act']),
                         ([], 'maps-65', True, False, 'Карты'))
        self.assertEqual(goal(view, 'hero-65')['urgency'], 'overdue')   # выход на карты позади
        same = first + zone('21:30:00', 65, 'G_Endgame_Town', 'Убежище в зиккурате') + zone('21:31:00', 68, 'MapCrypt', 'Карта')
        _, view, _ = build(same, plan=staged)
        self.assertEqual((view['step']['id'], view['onStep'], view['beyond']), ('maps-65', True, False))
        up = same + zone('21:40:00', 71, 'MapMire', 'Карта') + zone('21:50:00', 66, 'MapAugury', 'Карта', 2)
        _, view, _ = build(up, plan=staged)
        self.assertEqual((view['step']['id'], view['onStep']), ('maps-70', True))
        # зона кампании уровнем не считается: этап открывают только зоны, которых в плане нет
        _, _, problems = build(ACT1, plan=dict(staged, steps=staged['steps'] + [{'id': 'bad', 'level': 'x', 'name': 'Плохой'}]))
        self.assertEqual(problems, ['Шаг «bad»: level — целое число, и у такого шага нет ни зоны, ни события'])

    def test_area_with_a_level_of_its_own_does_not_open_a_map_stage(self):
        # Узел механики и арена босса живут на своём постоянном уровне («Увядшая ива» — всегда 79): игрок
        # бегает карты 73-го, зашёл к иве — этап «Карты 15–16» от этого не наступает. Какие зоны такие,
        # говорят данные игры (gamedata.own_level); без них правило прежнее.
        steps = [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
                 {'id': 'maps', 'zone': 'G_Endgame_Town', 'name': 'Выход на карты'},
                 {'id': 'maps-65', 'level': 65, 'name': 'Карты 1–5'},
                 {'id': 'maps-70', 'level': 70, 'name': 'Карты 6–10'},
                 {'id': 'maps-79', 'level': 79, 'name': 'Карты 15–16'}]
        plan = dict(PLAN, steps=steps, goals=[])
        lines = (zone('20:00:00', 1, 'G1_1', 'Берег реки') + zone('21:10:00', 65, 'G_Endgame_Town', 'Убежище в зиккурате')
                 + zone('21:20:00', 73, 'MapSteppe', 'Карта')
                 + zone('21:40:00', 79, 'MapUberBoss_Delirium', 'Увядшая ива')
                 + zone('21:50:00', 72, 'MapMarrow', 'Карта', 2))
        run, view, problems = build(lines, plan=plan)
        self.assertEqual((problems, view['step']['id']), ([], 'maps-79'))   # без данных игры — как раньше
        norm, _ = core.norm_plan(plan)
        view = core.derive(norm, run, 0, own_level={'MapUberBoss_Delirium'})
        self.assertEqual((view['step']['id'], view['onStep'], view['beyond']), ('maps-70', True, False))
        # настоящая карта 79-го уровня этап открывает
        run, _, _ = build(lines + zone('22:00:00', 79, 'MapCrypt', 'Карта', 3), plan=plan)
        view = core.derive(norm, run, 0, own_level={'MapUberBoss_Delirium'})
        self.assertEqual(view['step']['id'], 'maps-79')
        # какие зоны такие: уровень в данных выше уровня любого города
        import gamedata
        cat = {'areas': {'G_Endgame_Town': {'level': 65, 'town': True}, 'G1_town': {'level': 15, 'town': True},
                         'MapSteppe': {'level': 65, 'town': False}, 'G1_2': {'level': 2, 'town': False},
                         'MapUberBoss_Delirium': {'level': 79, 'town': False},
                         'MapUberBoss_Monolith': {'level': 74, 'town': False}}}
        self.assertEqual(gamedata.own_level(cat), {'MapUberBoss_Delirium', 'MapUberBoss_Monolith'})
        self.assertEqual(gamedata.own_level(None), frozenset())

    def test_only_an_atlas_map_opens_a_map_stage(self):
        # Этап карт открывает только карта атласа — зона, уровень которой игрок выбрал путевым камнем (код «Map…»).
        # Их вопрос 2026-12-02 про «Увядшую иву»: «если будет похожая зона на картах, это не всплывёт снова? там же не
        # только ива есть». В их логе «Руины ваал» на картах игра создаёт на уровень выше карты, из которой в них вошли
        # (66 после карты 65-го, 74 после 73-го): с карты T5 это 70 — уровень этапа «Карты 6–10». Так же комната
        # Испытания Сехем (уровень ключа и по одному на этаж), журнал экспедиции, узел механики и зона, которой в данных
        # игры ещё нет: ни одна этап не меняет — герой на своём этапе, пока не вложит камень постарше.
        steps = [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
                 {'id': 'maps', 'zone': 'G_Endgame_Town', 'name': 'Выход на карты'},
                 {'id': 'maps-65', 'level': 65, 'name': 'Карты 1–5'},
                 {'id': 'maps-70', 'level': 70, 'name': 'Карты 6–10'},
                 {'id': 'maps-75', 'level': 75, 'name': 'Карты 11–14'},
                 {'id': 'maps-79', 'level': 79, 'name': 'Карты 15–16'}]
        plan = dict(PLAN, steps=steps, goals=[])
        base = (zone('20:00:00', 1, 'G1_1', 'Берег реки') + zone('21:10:00', 65, 'G_Endgame_Town', 'Убежище в зиккурате')
                + zone('21:20:00', 69, 'MapSteppe', 'Карта'))
        hub = zone('21:30:00', 65, 'G_Endgame_Town', 'Убежище в зиккурате')
        for code, level, name in (('IncursionHubEndgame', 70, 'Руины ваал'), ('Sanctum_4_Foyer_1', 79, 'Испытание Сехем'),
                                  ('ExpeditionLogBook_Atoll', 78, 'Атолл'), ('ChayulaLeague', 65, 'Монастырь Хранителей'),
                                  ('BossRush_Area1', 80, 'Арена'), ('Abyss_Hub', 22, 'Колодец душ'), ('NewHub_1', 80, 'Новый узел')):
            # прямо из карты и обратно на неё — и из убежища с возвратом в него
            inside = base + zone('21:40:00', level, code, name, 7) + zone('21:50:00', 69, 'MapSteppe', 'Карта')
            _, view, problems = build(inside, plan=plan)
            self.assertEqual((problems, view['step']['id'], view['onStep'], view['beyond']), ([], 'maps-65', True, False), code)
            _, view, _ = build(base + hub + zone('21:40:00', level, code, name, 7) + zone('21:50:00', 65, 'G_Endgame_Town', 'Убежище'),
                               plan=plan)
            self.assertEqual(view['step']['id'], 'maps-65', code)
            # пока герой в такой зоне, он на своём этапе карт: не «ушёл с маршрута»
            _, view, _ = build(base + zone('21:40:00', level, code, name, 7), plan=plan)
            self.assertEqual((view['step']['id'], view['onStep'], view['beyond']), ('maps-65', True, False), code)
        # карта атласа 70-го уровня этап открывает — и та, которой в данных игры ещё нет
        for code in ('MapMire', 'MapBrandNew'):
            _, view, _ = build(base + hub + zone('21:40:00', 70, code, 'Карта', 8), plan=plan)
            self.assertEqual((view['step']['id'], view['onStep']), ('maps-70', True), code)

    def test_filter_is_checked_for_the_zone_the_hero_goes_to(self):
        # Фильтр проверяется для зоны, где герой сейчас; в городе — для последней боевой зоны: в неё возвращаются.
        # Но с шага без своей боевой зоны (шаг-город «Выход на карты», шаг по событию) возвращаться некуда: из
        # города идут на шаг впереди. Фильтр для карт (правила с AreaLevel >= 65), загруженный в убежище,
        # проверяется для этапа карт, а не для последней зоны кампании 64-го уровня.
        steps = [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
                 {'id': 'estate', 'zone': 'P1_6', 'name': 'Поместье Холтен'},
                 {'id': 'maps', 'zone': 'G_Endgame_Town', 'name': 'Выход на карты'},
                 {'id': 'maps-65', 'level': 65, 'name': 'Карты 1–5'},
                 {'id': 'maps-70', 'level': 70, 'name': 'Карты 6–10'}]
        plan = dict(PLAN, steps=steps, goals=[{'id': 'sc', 'group': 'Проверка', 'title': 'Скипетр', 'need': 'maps-65'}])
        norm, problems = core.norm_plan(plan)
        self.assertEqual(problems, [])

        def look(lines, plan=plan, norm=norm, **more):
            run, _, _ = build(lines, plan=plan)
            view = core.derive(norm, run, 0, lambda level: {'sc': 'show' if level >= 65 else 'hide'}, **more)
            return view['step']['id'], view['filter']['level'], goal(view, 'sc')['ground']

        camp = zone('20:00:00', 1, 'G1_1', 'Берег реки') + zone('20:30:00', 64, 'P1_6', 'Поместье Холтен')
        self.assertEqual(look(camp), ('estate', 64, 'hide'))                        # в боевой зоне — её уровень
        # город посреди шага боевой зоны: вернутся в неё же
        self.assertEqual(look(camp + zone('20:40:00', 64, 'P1_Town', 'Караван Ардура')), ('estate', 64, 'hide'))
        # убежище, откуда ходят на карты: шаг-город, впереди этап карт с 65-го уровня
        hub = camp + zone('21:00:00', 65, 'G_Endgame_Town', 'Убежище в зиккурате')
        self.assertEqual(look(hub), ('maps', 65, 'show'))
        # с этого шага вернулись в зону кампании — проверяется она; снова убежище — снова этап карт
        back = hub + zone('21:05:00', 64, 'P1_6', 'Поместье Холтен', 2)
        self.assertEqual(look(back), ('maps', 64, 'hide'))
        self.assertEqual(look(back + zone('21:08:00', 65, 'G_Endgame_Town', 'Убежище в зиккурате')), ('maps', 65, 'show'))
        # на карте — уровень карты; в убежище между картами — уровень последней карты, а не следующего этапа
        first = hub + zone('21:10:00', 66, 'MapAugury', 'Карта')
        self.assertEqual(look(first), ('maps-65', 66, 'show'))
        self.assertEqual(look(first + zone('21:20:00', 65, 'G_Endgame_Town', 'Убежище в зиккурате')), ('maps-65', 66, 'show'))
        # готовый словарь вместо функции — как раньше; уровень проверки страница знает и тогда
        run, _, _ = build(hub, plan=plan)
        view = core.derive(norm, run, 0, {'sc': 'hide'})
        self.assertEqual((view['filter']['level'], goal(view, 'sc')['ground']), (65, 'hide'))
        self.assertIsNone(goal(core.derive(norm, run, 0), 'sc')['ground'])

        # Шаг по событию: после вознесения в городе — зона шага впереди. Её уровень называют данные игры; у зоны
        # там младший уровень, поэтому ниже последней боевой зоны проверка не опускается.
        steps = [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
                 {'id': 'trial', 'zone': 'G2_13', 'name': 'Испытание Сехем'},
                 {'id': 'after', 'event': 'ascend', 'name': 'После вознесения'},
                 {'id': 'pass', 'zone': 'G2_5_1', 'name': 'Перевал'}]
        plan2 = dict(PLAN, steps=steps, goals=[{'id': 'sc', 'group': 'Проверка', 'title': 'Скипетр', 'need': 'pass'}])
        norm2, problems = core.norm_plan(plan2)
        self.assertEqual(problems, [])
        risen = (zone('20:00:00', 1, 'G1_1', 'Берег реки') + zone('20:30:00', 22, 'G2_13', 'Испытание Сехем')
                 + [ascend('20:50:00')])
        self.assertEqual(look(risen, plan2, norm2, zone_levels={'G2_5_1': 70})[:2], ('after', 22))   # ещё в испытании
        town = risen + zone('21:00:00', 32, 'G2_town', 'Караван Ардура')
        self.assertEqual(look(town, plan2, norm2, zone_levels={'G2_5_1': 70}), ('after', 70, 'show'))
        self.assertEqual(look(town, plan2, norm2, zone_levels={'G2_5_1': 21}), ('after', 22, 'hide'))
        self.assertEqual(look(town, plan2, norm2), ('after', 22, 'hide'))                   # данных игры нет

        # сама функция: шага ещё нет, боевой зоны ещё не было, впереди ничего с уровнем
        z = lambda code, level: {'code': code, 'level': level}      # noqa: E731
        self.assertEqual(core.ground_level(steps, None, None, None), 1)
        self.assertEqual(core.ground_level(steps, None, z('G1_town', 15), None), 1)
        self.assertEqual(core.ground_level(steps[:3], 2, z('G2_town', 32), z('G2_13', 22), {'G2_5_1': 70}), 22)
        import gamedata
        # уровень зоны впереди — по правилу игры (флаги таблицы зон): из каравана после Костяных ям Кет — 23, а не 21
        road = [{'id': 'pits', 'zone': 'G2_5_2'}, {'id': 'caravan', 'zone': 'G2_town'}, {'id': 'keth', 'zone': 'G2_4_1'}]
        rule = gamedata.zone_rule({'areas': ZONE_TABLE})
        self.assertEqual(core.ground_level(road, 1, z('G2_town', 32), z('G2_5_2', 22), ZONE_LEVELS), 22)
        self.assertEqual(core.ground_level(road, 1, z('G2_town', 32), z('G2_5_2', 22), ZONE_LEVELS, rule,
                                           frozenset({'G2_5_1', 'G2_5_2'})), 23)
        cat = {'areas': {'G1_town': {'level': 15, 'town': True}, 'G1_2': {'level': 2, 'town': False},
                         'G_login': {'level': 0, 'town': False}, 'X': {'town': False}}}
        self.assertEqual(gamedata.zone_levels(cat), {'G1_2': 2})
        self.assertEqual(gamedata.zone_levels(None), {})

    def test_gem_level_runs_from_the_starting_level_to_what_the_hero_can_wear(self):
        # Уровень камня — лесенка, как тир аффикса: «моё» и «актуальное». Ступени в плане не пишут: они
        # идут от стартового уровня умения (gemFrom) по таблице gemLevels — с какого уровня героя камень
        # такого уровня носят. Стартовый уровень приходит вместе с умением: «нет уровня» не бывает.
        # В плане пишут только уровни со сроком — по ним и опаздывают.
        steps = [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
                 {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл'},
                 {'id': 'vastiri', 'zone': 'G2_1', 'name': 'Окраины Вастири'},
                 {'id': 'trial', 'zone': 'G2_13', 'name': 'Испытание Сехем'}]
        goals = [{'id': 'skill-mage', 'group': 'Навыки', 'kind': 'skill', 'title': 'Маг', 'need': 'clearfell',
                  'gemFrom': 3},
                 {'id': 'gem5-mage', 'group': 'Навыки', 'kind': 'gem', 'part': 'level', 'for': 'skill-mage',
                  'title': '5', 'need': 'vastiri'}]
        plan = dict(PARTS, steps=steps, goals=goals, gemLevels=[0, 3, 6, 10, 14, 18])
        hero10 = ACT1 + [lvl('20:30:00', 10)]
        vastiri = hero10 + zone('22:00:00', 16, 'G2_1', 'Окраины Вастири')
        trial = vastiri + zone('23:00:00', 22, 'G2_13', 'Испытание Сехем')

        def level(lines, *marked):
            _, view, problems = build(lines, [(g, 2) for g in marked], plan=plan)
            self.assertEqual(problems, [])
            return view, part(holder(view, 'skill:skill-mage'), 'level')

        # камня ещё нет — нет и уровня; ступени от стартового до последнего в таблице
        view, lad = level(hero10)
        self.assertEqual(lad['chain'], ['gem3-mage', 'gem4-mage', 'gem5-mage', 'gem6-mage'])
        self.assertEqual((lad['label'], lad['have']), ('уровень камня', None))
        # камень взяли: стартовый уровень есть сам; актуальный — тот, что герой уже может носить
        view, lad = level(hero10, 'skill-mage')
        self.assertEqual(ids(lad), ('gem3-mage', None, 'gem4-mage', 'gem5-mage'))
        # стартовый уровень приходит с камнем (locked): нажатием его не снять
        self.assertEqual((lad['have']['locked'], lad['top']['id'], lad['gap']), (True, 'gem4-mage', 1))
        self.assertEqual(lad['later']['since'], 'с 14 уровня')
        # подняли на один — в ногу с уровнем героя
        view, lad = level(hero10, 'skill-mage', 'gem4-mage')
        self.assertEqual((ids(lad), lad['gap'], lad['have']['status'], lad['have']['locked']),
                         (('gem4-mage', None, None, 'gem5-mage'), 0, 2, False))
        # уровень со сроком горит на своём шаге, даже когда героя для него ещё не хватает; что мешает — под ним
        view, lad = level(vastiri, 'skill-mage')
        due = view['step']['goals'][0]
        self.assertEqual((due['id'], due['urgency'], due['fact']), ('gem5-mage', 'due', 'с 14 уровня'))
        self.assertEqual((lad['top']['id'], lad['gap'], lad['next']['id']), ('gem5-mage', 2, 'gem4-mage'))
        self.assertEqual((lad['next']['urgency'], lad['next']['aim']), ('due', '5'))
        # шаг позади — в списке опозданий сам уровень со сроком, а ближайшая ступень берёт его срочность:
        # по ней плитка умения видит, что камень отстаёт от плана, на сколько шагов и чего план требует
        view, lad = level(trial, 'skill-mage')
        self.assertEqual([g['id'] for g in view['overdue']], ['gem5-mage'])
        self.assertEqual((lad['next']['id'], lad['next']['urgency'], lad['next']['late'], lad['next']['aim']),
                         ('gem4-mage', 'overdue', 1, '5'))
        row = holder(view, 'skill:skill-mage')
        self.assertEqual((row['state'], row['late']), ('overdue', 1))
        # камень поднят до уровня плана — опоздания нет, выше него сроков нет
        view, lad = level(trial, 'skill-mage', 'gem4-mage')
        self.assertEqual((lad['next']['id'], lad['next']['urgency']), ('gem5-mage', 'overdue'))
        # сразу на 5 (камень 5-го уровня поверх стартового): ступень между ними закрыта
        view, lad = level(trial, 'skill-mage', 'gem5-mage')
        self.assertEqual((lad['have']['id'], lad['gap'], view['overdue']), ('gem5-mage', 0, []))
        self.assertEqual(goal(view, 'gem4-mage')['urgency'], 'closed')
        view, lad = level(trial + [lvl('23:30:00', 18)], 'skill-mage', 'gem5-mage')
        self.assertEqual((lad['top']['id'], lad['gap'], lad['next']['id']), ('gem6-mage', 1, 'gem6-mage'))
        # без таблицы лесенку не построить; уровня ниже стартового у умения не бывает
        _, _, problems = build(ACT1, plan=dict(plan, gemLevels=[]))
        self.assertEqual(problems, ['Умение «skill-mage»: нет таблицы gemLevels'])
        low = {'id': 'gem2-mage', 'kind': 'gem', 'part': 'level', 'for': 'skill-mage', 'title': '2'}
        _, _, problems = build(ACT1, plan=dict(plan, goals=goals + [low]))
        self.assertEqual(problems, ['Цель «gem2-mage»: уровня камня 2 у умения «skill-mage» не бывает'])

    def test_skill_taken_early_lists_every_level_the_hero_can_wear(self):
        """Умение взяли раньше плана: в списке уровней камня — все уровни, какие герой уже может носить, а не только
        стартовый (их заметка 2026-11-24: в игре камень был выше стартового, а выбрать такой уровень было нельзя)."""
        steps = [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
                 {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл'},
                 {'id': 'vastiri', 'zone': 'G2_1', 'name': 'Окраины Вастири'}]
        hero10 = ACT1 + [lvl('20:30:00', 10)]
        for need in ('vastiri', 'clearfell'):          # шаг умения впереди — и уже настал: список один и тот же
            goals = [{'id': 'skill-mage', 'group': 'Навыки', 'kind': 'skill', 'title': 'Маг', 'need': need, 'gemFrom': 3}]
            plan = dict(PARTS, steps=steps, goals=goals, gemLevels=[0, 3, 6, 10, 14, 18])
            for marks in ([], [('skill-mage', 2)]):
                _, view, problems = build(hero10, marks, plan=plan)
                self.assertEqual(problems, [])
                lad = part(holder(view, 'skill:skill-mage'), 'level')
                # герою 10: камень 4-го уровня он уже носит, 5-го (с 14) — ещё нет
                self.assertEqual([(r['id'], r['open']) for r in lad['rungs']],
                                 [('gem3-mage', True), ('gem4-mage', True), ('gem5-mage', False), ('gem6-mage', False)])

    def test_goal_with_a_number_says_how_much_there_is_now(self):
        """У цели, где нужное — число, сказано, сколько есть сейчас (now): уровень героя, уровень камня, стат на
        предмете, запомненном в слоте, — по разнице видно, срочно ли (их замечание 2026-11-25: нужный уровень камня
        был виден, а какой у камня сейчас — нет). Пустая строка — сейчас ничего нет; None — цель не о числе или
        программа не знает (предмет слота не запомнен)."""
        steps = [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
                 {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл'},
                 {'id': 'vastiri', 'zone': 'G2_1', 'name': 'Окраины Вастири'},
                 {'id': 'trial', 'zone': 'G2_13', 'name': 'Испытание Сехем'}]
        goals = [{'id': 'any', 'slot': 'weapon', 'title': 'любое', 'any': True, 'soft': True},
                 {'id': 'spirit', 'slot': 'weapon', 'part': 'spirit', 'label': 'дух скипетра', 'stat': 'spirit',
                  'min': 120, 'title': 'от 120', 'need': 'vastiri'},
                 {'id': 'ally', 'slot': 'weapon', 'part': 'ally', 'label': 'урон союзников', 'stat': 'ally_damage',
                  'min': 75, 'title': 'от 75%', 'need': 'vastiri'},
                 {'id': 'minion', 'slot': 'weapon', 'part': 'minion', 'label': 'уровень умений приспешников',
                  'stat': 'minion_level', 'min': 3, 'title': 'от +3', 'need': 'vastiri'},
                 {'id': 'skill-mage', 'group': 'Навыки', 'kind': 'skill', 'title': 'Маг', 'need': 'clearfell',
                  'gemFrom': 3},
                 {'id': 'gem5-mage', 'group': 'Навыки', 'kind': 'gem', 'part': 'level', 'for': 'skill-mage',
                  'title': '5', 'need': 'vastiri'},
                 {'id': 'hero-16', 'group': 'Уровень', 'title': '16 уровень героя', 'reach': 16, 'need': 'vastiri'},
                 {'id': 'gold', 'group': 'Ресурсы', 'title': 'Золото', 'need': 'vastiri'}]
        plan = dict(PARTS, steps=steps, goals=goals, gemLevels=[0, 3, 6, 10, 14, 18])
        vastiri = ACT1 + [lvl('20:30:00', 10)] + zone('22:00:00', 16, 'G2_1', 'Окраины Вастири')
        trial = vastiri + zone('23:00:00', 22, 'G2_13', 'Испытание Сехем')

        def state(lines=vastiri, marks=(), gear=None):
            run, view, problems = build(lines, [(g, 2) for g in marks], plan=plan)
            self.assertEqual(problems, [])
            if gear is not None:
                run.gear = gear
                view = core.derive(core.norm_plan(plan)[0], run, 0)
            return view

        def now(view, where='step'):
            found = view['step']['goals'] if where == 'step' else view[where]
            return {g['id']: g['now'] for g in found}

        # уровень героя — из лога; камня умения ещё нет — пусто; предмет слота не запомнен — о стате программа не знает;
        # цель не о числе — None
        self.assertEqual(now(state()), {'spirit': None, 'ally': None, 'minion': None, 'gem5-mage': '', 'hero-16': '10',
                                        'gold': None})
        # умение взяли: у камня стартовый уровень; подняли — тот, до которого подняли
        self.assertEqual(now(state(marks=['skill-mage']))['gem5-mage'], '3')
        view = state(marks=['skill-mage', 'gem4-mage'])
        self.assertEqual(now(view)['gem5-mage'], '4')
        # то же число у ступени в строке умения (её копия в лесенке) и у закрытых ступеней под ней
        lad = part(holder(view, 'skill:skill-mage'), 'level')
        self.assertEqual((lad['next']['id'], lad['next']['now'], lad['have']['now']), ('gem5-mage', '4', '4'))
        self.assertEqual(goal(view, 'gem5-mage')['now'], '4')
        # стат — с предмета, запомненного в слоте, в том же виде, что и нужное: «от +3» — «+1», «от 75%» — «60%»
        got = now(state(gear={'weapon/': {'spirit': 95.0, 'ally_damage': 60, 'minion_level': 1}}))
        self.assertEqual((got['spirit'], got['ally'], got['minion']), ('95', '60%', '+1'))
        # стата на предмете нет — пусто; набранное число называется так же (цель сделана — страница его не покажет)
        got = now(state(gear={'weapon/': {'spirit': 123}}))
        self.assertEqual((got['spirit'], got['ally'], got['minion']), ('123', '', ''))
        # шаг позади: в опозданиях у цели то же «сейчас» — по нему решают, что навёрстывать первым
        late = now(state(trial, ['skill-mage'], {'weapon/': {'spirit': 95}}), 'overdue')
        self.assertEqual((late['gem5-mage'], late['hero-16'], late['spirit'], late['ally']), ('3', '10', '95', ''))

    def test_checks_are_what_does_not_live_in_a_holder(self):
        _, view, _ = build(ACT1, plan=PARTS)
        self.assertEqual([(c['name'], [g['id'] for g in c['goals']]) for c in view['checks']],
                         [('Ресурсы', ['gold'])])
        self.assertEqual([(g['id'], g['holder']) for g in view['overdue']], [('minion-1', True)])

    def test_retired_things_leave_the_rows(self):
        marks = [('bow-1', 2), ('gold', 2), ('sc-any', 1), ('shield', 1), ('grenade', 2)]
        _, view, _ = build(TRIAL + [ascend('23:30:00')], marks, plan=KITS)
        # граната взята и «Снять» не нажат: она у героя, пока её не снимут (их «да» 2026-12-14), — со своим «снять»
        self.assertEqual([r['id'] for r in view['holders']], ['slot:weapon:', 'slot:offhand:', 'skill:grenade', 'skill:skeleton'])
        self.assertEqual(holder(view, 'skill:grenade')['dropLate'], 1)
        weapon = holder(view, 'slot:weapon:')
        # строка оружия — то, что план ждёт сейчас: самострел ушёл со своим периодом, скипетр ищут (отметка «в рюкзаке»
        # прежних забегов ничего не значит), +2 — позже
        self.assertEqual(ids(weapon['base']), (None, None, 'sc-any', 'sc-plus2'))
        self.assertEqual((weapon['state'], holder(view, 'slot:offhand:')['state']), ('overdue', 'overdue'))
        self.assertEqual(view['stash'], [])

    def test_retired_item_takes_its_affix_rows_along(self):
        """Аффикс снятой вещи уходит вместе с ней: строка «стихийный урон» самострела
        не остаётся в слоте оружия, когда носят уже скипетр."""
        plan = dict(KITS, goals=KITS['goals'] + [
            {'id': 'bow-elem', 'slot': 'weapon', 'until': 'trial', 'part': 'elem',
             'label': 'префикс · стихийный урон (любой)', 'tier': 10, 'need': 'clearfell'},
            {'id': 'bow-elem-9', 'slot': 'weapon', 'until': 'trial', 'part': 'elem', 'tier': 9},
            {'id': 'sc-minion', 'slot': 'weapon', 'use': 'after', 'part': 'minion',
             'label': 'суффикс · приспешники', 'title': '+1', 'tier': 4},
        ])
        marks = [('bow-1', 2), ('bow-elem', 2)]
        # пока носят самострел — его аффикс в строке оружия; аффикс скипетра — цель «позже», отдельной строки запаса нет
        _, view, problems = build(ACT2, marks, plan=plan)
        self.assertEqual(problems, [])
        self.assertEqual([p['key'] for p in holder(view, 'slot:weapon:')['parts']], ['elem'])
        # (строка у слота есть всегда: во второй руке план сейчас ничего не ждёт, но надеть в неё можно)
        self.assertEqual([r['id'] for r in view['holders']], ['slot:weapon:', 'slot:offhand:', 'skill:grenade'])
        self.assertEqual((holder(view, 'slot:offhand:')['base'], holder(view, 'slot:offhand:')['state']), (None, 'idle'))
        self.assertEqual(goal(view, 'sc-minion'), None)        # срока нет — ни на какой карточке шага её нет
        # после вознесения в строке оружия — только аффиксы скипетра; самострел целиком среди снятого
        _, view, _ = build(TRIAL + [ascend('23:30:00')], marks, plan=plan)
        self.assertEqual([p['key'] for p in holder(view, 'slot:weapon:')['parts']], ['minion'])
        retired = {g['id'] for r in view['retired'] if r['id'] == 'trial' for g in r['goals']}
        self.assertTrue({'bow-1', 'bow-elem'} <= retired)
        # тир без срока, до которого так и не дошли, целью не был — в разборе его нет
        self.assertNotIn('bow-elem-9', retired)


# Боссы — цели вида boss на своём шаге: обязательный (must), с наградой (группа, иногда reward
# для автоотметки по логу) и необязательный без награды (soft).
BOSSES = dict(ROUTE, goals=ROUTE['goals'] + [
    {'id': 'boss-miller', 'kind': 'boss', 'must': True, 'title': 'Мельник', 'need': 'riverbank'},
    {'id': 'boss-beira', 'kind': 'boss', 'group': 'Награды', 'title': 'Бейра: +10% холода',
     'reward': 'base_cold_damage_resistance_%', 'need': 'clearfell'},
    {'id': 'boss-king', 'kind': 'boss', 'must': True, 'title': 'Ржавый король', 'need': 'redvale'},
    {'id': 'boss-druid', 'kind': 'boss', 'soft': True, 'title': 'Друид', 'need': 'tangle'},
    {'id': 'boss-relic', 'kind': 'boss', 'group': 'Награды', 'title': 'Страж: реликвия', 'need': 'tangle'},
    {'id': 'hut', 'group': 'Награды', 'title': 'Хижина: +2 очка', 'reward': 'passive_points', 'need': 'cemetery'},
])
NO_REWARD = [line for line in RUN_LINES if 'сопротивлению' not in line]
CEMETERY = zone('21:39:18', 7, 'G1_7', 'Кладбище Вечных')


def points(t):
    return ['%s %s 1000 abcd [INFO Client 1] : Вы получили 2 очка пассивных умений для набора оружия.' % (DAY, t)]


def boss(view, step, gid):
    card = next(c for c in view['cards'] if c['id'] == step)
    return next(b for b in card['bosses'] if b['id'] == gid)


class BossTest(unittest.TestCase):
    def test_bosses_sit_on_their_step(self):
        _, view, problems = build(RUN_LINES, plan=BOSSES)
        self.assertEqual(problems, [])
        self.assertEqual([[b['id'] for b in c['bosses']] for c in view['cards']],
                         [['boss-miller'], ['boss-beira'], [], ['boss-king'], [], ['boss-druid', 'boss-relic'], [], []])
        # босс с наградой подписан как босс, а не как награда
        self.assertEqual({b['kind'] for c in view['cards'] for b in c['bosses']}, {'босс'})
        # до своей карты босс — «позже»
        king = boss(view, 'redvale', 'boss-king')
        self.assertEqual((king['urgency'], king['since'], king['must']), ('early', 'с шага «Красная Долина»', True))
        _, _, problems = build(RUN_LINES, plan=dict(BOSSES, goals=BOSSES['goals'] + [
            {'id': 'x', 'kind': 'boss', 'title': 'x'}]))
        self.assertEqual(problems, ['Босс «x»: не указан шаг (need)'])

    def test_must_boss_closes_itself_when_the_step_is_behind(self):
        full = RUN_LINES + RUN_TAIL
        _, view, _ = build(upto(full, gen('21:13:41', 15, 'G1_town')), plan=BOSSES)
        king = boss(view, 'redvale', 'boss-king')
        self.assertEqual((view['step']['id'], king['urgency'], king['locked']), ('redvale', 'due', False))
        # шаг позади — обязательный босс убит, отмечать его не нужно
        _, view, _ = build(full, plan=BOSSES)
        king = boss(view, 'redvale', 'boss-king')
        self.assertEqual((king['urgency'], king['locked']), ('done', True))
        miller = boss(view, 'riverbank', 'boss-miller')
        self.assertEqual((miller['urgency'], miller['locked']), ('done', True))
        self.assertEqual(view['missed'], [])

    def test_reward_in_the_log_marks_the_boss(self):
        _, view, _ = build(RUN_LINES, plan=BOSSES)
        beira = boss(view, 'clearfell', 'boss-beira')
        self.assertEqual((beira['urgency'], beira['locked'], beira['auto']), ('done', True, True))

    def test_boss_death_is_heard_in_the_log(self):
        # После боя кто-то всегда говорит одно и то же: по этой реплике босс отмечается сам, не дожидаясь
        # следующей карты. Если реплику в игре поменяют, обязательного босса закроет маршрут, как раньше.
        plan = dict(BOSSES, goals=[dict(g, heard=['AsalaDone', 'AsalaDone2']) if g['id'] == 'boss-king' else g
                                   for g in BOSSES['goals']])
        before = upto(RUN_LINES + RUN_TAIL, gen('21:13:41', 15, 'G1_town'))     # на шаге «Красная Долина»
        _, view, problems = build(before, plan=plan)
        self.assertEqual(problems, [])
        king = boss(view, 'redvale', 'boss-king')
        self.assertEqual((king['urgency'], king['auto'], king['locked']), ('due', True, False))
        _, view, _ = build(before + [say('21:10:00', 'Асала', '<<set:F>><<set:S>>Дело сделано.')], plan=plan)
        king = boss(view, 'redvale', 'boss-king')
        self.assertEqual((view['step']['id'], king['urgency'], king['locked']), ('redvale', 'done', True))
        self.assertEqual(view['history'][0]['text'], 'Босс убит: Ржавый король')
        # та же реплика на чужой карте босса не закрывает
        _, view, _ = build(RUN_LINES + [say('20:41:00', 'Асала', 'Дело сделано.')], plan=plan)
        self.assertEqual(boss(view, 'redvale', 'boss-king')['urgency'], 'early')

    def test_goal_not_tied_to_a_map_is_heard_anywhere(self):
        # Части оружия собирают на любых островах, а нужны они к одному шагу: такая цель (не босс,
        # не задание карты, не награда) отмечается по реплике, где бы та ни прозвучала.
        goals = BOSSES['goals'] + [{'id': 'piece-1', 'kind': 'resource', 'group': 'Ресурсы', 'title': 'Часть оружия 1',
                                    'heard': 'HoodedPiece1', 'need': 'cemetery'}]
        plan = dict(BOSSES, goals=goals)
        lines = RUN_LINES + [say('20:41:00', 'Скрытный', '<<set:F>>Теперь мы должны найти остальные. Поспеши.')]
        _, view, problems = build(lines, plan=plan)
        self.assertEqual(problems, [])
        piece = next(g for grp in view['checks'] for g in grp['goals'] if g['id'] == 'piece-1')
        self.assertEqual((piece['urgency'], piece['closedBy']), ('done', 'phrase'))
        # без реплики цель ждёт своего шага
        _, view, _ = build(RUN_LINES, plan=plan)
        piece = next(g for grp in view['checks'] for g in grp['goals'] if g['id'] == 'piece-1')
        self.assertEqual(piece['urgency'], 'seek')
        # Ту же реплику ждёт и босс карты, где часть подбирают: она засчитывается обоим, но боссу —
        # только на своей карте, и в журнал попадает каждая засчитанная цель.
        phrase = 'HoodedPiece1'
        goals2 = [dict(g, heard=phrase) if g['id'] in ('boss-king', 'boss-beira') else g for g in goals]
        before = upto(RUN_LINES + RUN_TAIL, gen('21:13:41', 15, 'G1_town'))     # на шаге «Красная Долина»
        _, view, _ = build(before + [say('21:10:00', 'Скрытный', 'Теперь мы должны найти остальные. Поспеши.')], plan=dict(BOSSES, goals=goals2))
        got = {b['id']: b['closedBy'] for b in view['bosses'] if b['id'] in ('boss-king', 'boss-beira')}
        self.assertEqual(got, {'boss-king': 'phrase', 'boss-beira': 'reward'})
        self.assertEqual([h['text'] for h in view['history'][:2]], ['По логу: Часть оружия 1', 'Босс убит: Ржавый король'])

    def test_bosses_carry_their_properties(self):
        # Босс — сущность со свойствами: финальный босс акта, закрывает ли проход, как должен отмечаться
        # (реплика, награда, переход, рукой) и как отметился на деле. Ждали реплику, а босс закрылся
        # переходом — нестыковка: по ней план правят к следующему забегу.
        goals = [dict(g, heard='AsalaDone', final=True) if g['id'] == 'boss-king' else g
                 for g in BOSSES['goals']]
        plan = dict(BOSSES, goals=goals)
        _, view, problems = build(RUN_LINES + RUN_TAIL, [('boss-relic', 2)], plan=plan)   # Красная Долина пройдена
        self.assertEqual(problems, [])
        got = {b['id']: (b['final'], b['must'], b['expect'], b['closedBy'], b['mismatch']) for b in view['bosses']}
        self.assertEqual(got, {
            'boss-miller': (False, True, 'pass', 'pass', None),
            'boss-beira': (False, False, 'reward', 'reward', None),
            'boss-king': (True, True, 'phrase', 'pass', 'реплика не прозвучала'),
            'boss-druid': (False, False, 'hand', None, None),
            'boss-relic': (False, False, 'hand', 'hand', None)})
        # все боссы плана, по порядку маршрута
        self.assertEqual([b['id'] for b in view['bosses']],
                         ['boss-miller', 'boss-beira', 'boss-king', 'boss-druid', 'boss-relic'])
        # реплика прозвучала на своей карте — нестыковки нет
        lines = upto(RUN_LINES + RUN_TAIL, gen('21:13:41', 15, 'G1_town')) + [say('21:10:00', 'Асала', 'Дело сделано.')]
        _, view, _ = build(lines, plan=plan)
        king = next(b for b in view['bosses'] if b['id'] == 'boss-king')
        self.assertEqual((king['closedBy'], king['mismatch']), ('phrase', None))
        # награду отметили рукой, потому что строки в логе не было
        _, view, _ = build(NO_REWARD + RUN_TAIL, [('boss-beira', 2)], plan=plan)
        beira = next(b for b in view['bosses'] if b['id'] == 'boss-beira')
        self.assertEqual((beira['closedBy'], beira['mismatch']), ('hand', 'награды в логе не было'))

    def test_reward_the_log_never_names_is_not_promised(self):
        # Игра 1.0 пишет в лог только об очках пассивных умений: правило каталога logRewards называет коды наград, о которых
        # лог этой версии пишет. Босса с другой наградой («+10% к сопротивлению холоду») программа сама по строке лога
        # не отметит — и не обещает: «отметьте сами», без нестыковки «награды в логе не было». Строка всё же пришла
        # (игра её вернула) — цель отметится, как раньше. Правила нет (0.5.5) — программа ждёт строку, как раньше.
        rule = {'rules': {'logRewards': ['passive_points']}}
        _, view, problems = build(NO_REWARD + RUN_TAIL, [('boss-beira', 2)], plan=BOSSES, catalog=rule)
        self.assertEqual(problems, [])
        beira = next(b for b in view['bosses'] if b['id'] == 'boss-beira')
        self.assertEqual((beira['expect'], beira['closedBy'], beira['mismatch'], beira['auto']), ('hand', 'hand', None, False))
        # не отмечена — срок у неё есть, обещания «отметит программа» нет
        _, view, _ = build(NO_REWARD, plan=BOSSES, catalog=rule)
        beira = next(b for b in view['bosses'] if b['id'] == 'boss-beira')
        self.assertEqual((beira['expect'], beira['auto'], beira['closedBy']), ('hand', False, None))
        # строка награды всё же есть в логе — цель закрыта ею
        _, view, _ = build(RUN_LINES + RUN_TAIL, plan=BOSSES, catalog=rule)
        beira = next(b for b in view['bosses'] if b['id'] == 'boss-beira')
        self.assertEqual((beira['urgency'], beira['closedBy'], beira['mismatch']), ('done', 'reward', None))
        # реплика у такой цели есть — программа ждёт реплику
        heard = dict(BOSSES, goals=[dict(g, heard='AsalaDone') if g['id'] == 'boss-beira' else g for g in BOSSES['goals']])
        _, view, _ = build(NO_REWARD, plan=heard, catalog=rule)
        beira = next(b for b in view['bosses'] if b['id'] == 'boss-beira')
        self.assertEqual((beira['expect'], beira['auto']), ('phrase', True))
        # правила нет (каталог 0.5.5) — как раньше: программа ждёт строку награды
        _, view, _ = build(NO_REWARD, plan=BOSSES, catalog={'rules': {}})
        beira = next(b for b in view['bosses'] if b['id'] == 'boss-beira')
        self.assertEqual((beira['expect'], beira['auto']), ('reward', True))

    def test_boss_death_can_sound_in_several_ways(self):
        # Победа звучит не всегда одинаково: то босс сдаётся сам, то о его поражении объявляет другой.
        # Поле heard берёт и список — хватит любой реплики. Обращение по роду героя в логе записано
        # обоими вариантами с разметкой («<if:MS>{…}<elif:FS>{…}») — фраза сравнивается без неё.
        plan = dict(BOSSES, goals=[dict(g, heard=['YamaDefeat', 'NavaliDefeat'])
                                   if g['id'] == 'boss-king' else g for g in BOSSES['goals']])
        before = upto(RUN_LINES + RUN_TAIL, gen('21:13:41', 15, 'G1_town'))     # на шаге «Красная Долина»
        self.assertEqual(core.heard_ids(core.norm_plan(plan)[0]), ('NavaliDefeat', 'YamaDefeat'))
        self.assertEqual(boss(build(before, plan=plan)[1], 'redvale', 'boss-king')['urgency'], 'due')
        for who, text in (('Яма', '<<set:F>><<set:S>><if:MS>{Ай! Хорошо, хорошо. Ты достоин.}<elif:FS>{Ай! Хорошо, хорошо. Ты достойна.}'),
                          ('Навали', '<<set:F>><if:MS>{Свершилось! Гость признан достойным!}<elif:FS>{Свершилось! Гостья признана достойной!}')):
            _, view, _ = build(before + [say('21:10:00', who, text)], plan=plan)
            self.assertEqual(boss(view, 'redvale', 'boss-king')['urgency'], 'done')
            self.assertEqual(view['history'][0]['text'], 'Босс убит: Ржавый король')
        # боевой выкрик с курсивом — не та реплика
        _, view, _ = build(before + [say('21:10:00', 'Яма', '<<set:F>><i>{Атул!}')], plan=plan)
        self.assertEqual(boss(view, 'redvale', 'boss-king')['urgency'], 'due')
        # прозвучали обе реплики — в журнале босс назван один раз
        both = [say('21:10:00', 'Яма', 'Ай! Хорошо, хорошо. Ты достоин.'), say('21:10:20', 'Навали', 'Свершилось! Гость признан достойным!')]
        _, view, _ = build(before + both, plan=plan)
        self.assertEqual([h['text'] for h in view['history']].count('Босс убит: Ржавый король'), 1)

    def test_skipped_boss_with_a_reward_stays_lit(self):
        lines = NO_REWARD + RUN_TAIL
        _, view, _ = build(lines, plan=BOSSES)
        beira = boss(view, 'clearfell', 'boss-beira')
        self.assertEqual((beira['urgency'], beira['place'], beira['locked']), ('overdue', True, False))
        # пропущенное называет карту, на которую возвращаться
        self.assertEqual([(g['id'], g['needName']) for g in view['missed']], [('boss-beira', 'Клирфелл')])
        # награды в логе ещё нет (книгу не прочли) — босса можно отметить рукой
        _, view, _ = build(lines, [('boss-beira', 2)], plan=BOSSES)
        beira = boss(view, 'clearfell', 'boss-beira')
        self.assertEqual((beira['urgency'], beira['locked']), ('done', False))
        self.assertEqual(view['missed'], [])
        self.assertEqual(view['history'][0]['text'], 'Босс: Бейра: +10% холода — готово')

    def test_reward_belongs_to_the_map_where_it_was_taken(self):
        plan = dict(ROUTE, goals=ROUTE['goals'] + [
            {'id': 'bell', 'kind': 'boss', 'group': 'Награды', 'title': 'Колокольщик: +2 очка',
             'reward': 'passive_points', 'need': 'clearfell'},
            {'id': 'hut', 'group': 'Награды', 'title': 'Хижина: +2 очка', 'reward': 'passive_points', 'need': 'cemetery'}])
        # обоих пропустили, с кладбища вернулись в Клирфелл и взяли очки там: это босс Клирфелла
        back = NO_REWARD + RUN_TAIL + CEMETERY + zone('21:50:00', 2, 'G1_2', 'Клирфелл', 5) + points('21:55:00')
        _, view, _ = build(back, plan=plan)
        self.assertEqual(view['step']['id'], 'cemetery')
        self.assertEqual([goal(view, x)['urgency'] for x in ('bell', 'hut')], ['done', 'due'])
        self.assertEqual(view['missed'], [])
        # босса убили раньше его шага, заглянув на его карту: награда всё равно его
        early = dict(ROUTE, goals=ROUTE['goals'] + [
            {'id': 'ahead', 'kind': 'boss', 'group': 'Награды', 'title': 'Босс зарослей: +2 очка',
             'reward': 'passive_points', 'need': 'tangle'}])
        _, view, _ = build(RUN_LINES + zone('20:40:40', 6, 'G1_6', 'Мрачные заросли', 9) + points('20:40:42'), plan=early)
        self.assertEqual((view['step']['id'], goal(view, 'ahead')['urgency']), ('grelwood-1', 'done'))

    def test_optional_boss_without_a_reward_leaves_silently(self):
        full = RUN_LINES + RUN_TAIL
        _, view, _ = build(full, plan=BOSSES)
        druid = boss(view, 'tangle', 'boss-druid')
        self.assertEqual((druid['urgency'], druid['soft'], druid['boss']), ('due', True, True))
        _, view, _ = build(full + CEMETERY, plan=BOSSES)
        self.assertEqual(boss(view, 'tangle', 'boss-druid')['urgency'], 'expired')
        # а босс с наградой (здесь без строки в логе — реликвия) остаётся гореть
        self.assertEqual([(g['id'], g['needName']) for g in view['missed']], [('boss-relic', 'Мрачные заросли')])
        self.assertEqual([g['id'] for g in view['overdue'] if g['place']], ['boss-relic'])

    def test_untouched_waypoint_of_a_passed_map_is_listed_as_skipped(self):
        # Точка перехода — тоже цель карты: ушли, не зайдя в её зону, — она горит в «Пропущено»
        # с названием карты, откуда её берут, и гаснет сама, когда лог покажет вход в эту зону.
        steps = [dict(s, touch=[{'zone': 'G1_3', 'name': 'Грязевая нора'}]) if s['id'] == 'clearfell' else s
                 for s in ROUTE['steps']]
        plan = dict(ROUTE, steps=steps)
        grelwood = zone('20:40:07', 4, 'G1_4', 'Грельвуд')
        on_map = upto(RUN_LINES, grelwood[0])
        _, view, problems = build(on_map, plan=plan)
        self.assertEqual(problems, [])
        # пока карта текущая, точка просто не отмечена
        self.assertEqual((view['step']['id'], view['step']['touch'], view['missed']),
                         ('clearfell', [{'name': 'Грязевая нора', 'done': False}], []))
        _, view, _ = build(RUN_LINES, plan=plan)
        self.assertEqual([(g['title'], g['needName'], g['locked'], g['urgency']) for g in view['missed']],
                         [('Точка: Грязевая нора', 'Клирфелл', True, 'overdue')])
        # в предупреждение «Опаздываю» точка не попадает: её место — рядом с пропущенными боссами
        self.assertEqual([g['id'] for g in view['overdue'] if g['id'].startswith('touch:')], [])
        # заглянули в зону точки перед уходом — пропущенного нет
        _, view, _ = build(on_map + zone('20:39:50', 3, 'G1_3', 'Грязевая нора') + grelwood, plan=plan)
        self.assertEqual((view['step']['id'], view['missed']), ('grelwood-1', []))

    def test_map_quest_is_tied_to_its_map_like_a_boss(self):
        # Реликвия карты: отмечают рукой, а пропущенная горит и называет карту.
        plan = dict(ROUTE, goals=ROUTE['goals'] + [
            {'id': 'relic', 'kind': 'quest', 'group': 'Награды', 'title': 'Реликвия', 'need': 'tangle'}])
        full = RUN_LINES + RUN_TAIL
        _, view, problems = build(RUN_LINES, plan=plan)
        self.assertEqual(problems, [])
        g = goal(view, 'relic')
        self.assertEqual((g['kind'], g['place'], g['urgency'], g['since']),
                         ('задание', True, 'early', 'с шага «Мрачные заросли»'))
        _, view, _ = build(full, plan=plan)
        self.assertEqual((goal(view, 'relic')['urgency'], goal(view, 'relic')['locked']), ('due', False))
        _, view, _ = build(full + CEMETERY, plan=plan)
        self.assertEqual([(g['id'], g['needName']) for g in view['missed']], [('relic', 'Мрачные заросли')])
        _, view, _ = build(full + CEMETERY, [('relic', 2)], plan=plan)
        self.assertEqual((goal(view, 'relic')['urgency'], view['missed']), ('done', []))
        self.assertEqual(view['history'][0]['text'], 'Реликвия — взято')

    def test_a_mechanic_is_a_goal_of_its_map_on_every_step_it_stands(self):
        # Механика (Бездна) — цель карты, как задание: на шаге она среди его целей, отмечают рукой; не отмеченная,
        # когда карта позади, — «пропущено» с названием карты. Одна механика стоит на нескольких шагах.
        plan = dict(ROUTE, goals=ROUTE['goals'] + [
            {'id': 'abyss-clearfell', 'kind': 'mechanic', 'group': 'Механики', 'title': 'Бездна (Abyss)', 'need': 'clearfell'},
            {'id': 'abyss-tangle', 'kind': 'mechanic', 'group': 'Механики', 'title': 'Бездна (Abyss)', 'need': 'tangle'}])
        on_map = upto(RUN_LINES, zone('20:40:07', 4, 'G1_4', 'Грельвуд')[0])
        _, view, problems = build(on_map, plan=plan)
        self.assertEqual(problems, [])
        card = next(c for c in view['cards'] if c['id'] == 'clearfell')
        g = next(x for x in card['goals'] if x['id'] == 'abyss-clearfell')
        self.assertEqual((view['step']['id'], g['kind'], g['place'], g['urgency'], g['locked'], g['boss']),
                         ('clearfell', 'механика', True, 'due', False, False))
        later = goal(view, 'abyss-tangle')
        self.assertEqual((later['urgency'], later['since']), ('early', 'с шага «Мрачные заросли»'))
        # ушли с карты, не отметив, — пропущено; отмеченная — сделана, и журнал говорит «Механика: …»
        _, view, _ = build(RUN_LINES, plan=plan)
        self.assertEqual([(g['id'], g['needName']) for g in view['missed']], [('abyss-clearfell', 'Клирфелл')])
        # в «Опаздываю» её нет: её место — рядом с пропущенными боссами
        self.assertNotIn('abyss-clearfell', [g['id'] for g in view['overdue'] if not g['place']])
        _, view, _ = build(RUN_LINES, [('abyss-clearfell', 2)], plan=plan)
        self.assertEqual((goal(view, 'abyss-clearfell')['urgency'], view['missed']), ('done', []))
        self.assertEqual(view['history'][0]['text'], 'Механика: Бездна (Abyss) — готово')
        # в общем состоянии забега механики — своей группой, по порядку маршрута
        self.assertEqual([g['id'] for c in view['checks'] if c['name'] == 'Механики' for g in c['goals']],
                         ['abyss-clearfell', 'abyss-tangle'])

    def test_a_cache_of_a_zone_is_a_goal_of_its_map(self):
        # Тайник зоны («Опасный клад») — цель карты: на шаге среди его целей, отмечают рукой; пропущенный — с картой
        plan = dict(ROUTE, goals=ROUTE['goals'] + [
            {'id': 'cache-trove', 'kind': 'cache', 'group': 'Тайники', 'title': 'Опасный клад (Embattled Trove)', 'need': 'clearfell'}])
        _, view, problems = build(RUN_LINES, plan=plan)
        self.assertEqual(problems, [])
        g = next(x for c in view['cards'] if c['id'] == 'clearfell' for x in c['goals'] if x['id'] == 'cache-trove')
        self.assertEqual((g['kind'], g['place'], g['urgency']), ('тайник', True, 'overdue'))
        self.assertEqual([(m['id'], m['needName']) for m in view['missed']], [('cache-trove', 'Клирфелл')])
        _, view, _ = build(RUN_LINES, [('cache-trove', 2)], plan=plan)
        self.assertEqual((goal(view, 'cache-trove')['urgency'], view['history'][0]['text']),
                         ('done', 'Опасный клад (Embattled Trove) — взято'))

    def test_a_camp_and_a_task_of_a_zone_are_marked_by_hand(self):
        # Лагерь («Паромщик») и задание зоны («Канальный рычаг») — цели карты: лог их не видит, отмечает игрок;
        # не отмеченные, когда карта позади, горят в «Пропущено», как всё остальное
        plan = dict(ROUTE, goals=ROUTE['goals'] + [
            {'id': 'camp-ferry', 'kind': 'camp', 'group': 'Лагеря', 'title': 'Паромщик (The Ferryman)', 'need': 'clearfell'},
            {'id': 'quest-lever', 'kind': 'quest', 'group': 'Задания', 'title': 'Канальный рычаг (Canal Lever)', 'need': 'clearfell'}])
        _, view, problems = build(RUN_LINES, plan=plan)
        self.assertEqual(problems, [])
        card = next(c for c in view['cards'] if c['id'] == 'clearfell')
        self.assertEqual([(g['id'], g['kind'], g['locked']) for g in card['goals'] if g['id'] in ('camp-ferry', 'quest-lever')],
                         [('camp-ferry', 'лагерь', False), ('quest-lever', 'задание', False)])
        self.assertEqual(sorted(m['id'] for m in view['missed'] if m['id'] in ('camp-ferry', 'quest-lever')), ['camp-ferry', 'quest-lever'])
        _, view, _ = build(RUN_LINES, [('quest-lever', 2)], plan=plan)
        self.assertEqual([m['id'] for m in view['missed'] if m['id'] in ('camp-ferry', 'quest-lever')], ['camp-ferry'])

    def test_only_bosses_with_a_reward_are_in_the_state(self):
        _, view, _ = build(RUN_LINES + RUN_TAIL, plan=BOSSES)
        self.assertEqual([g['id'] for c in view['checks'] if c['name'] == 'Награды' for g in c['goals']],
                         ['boss-beira', 'boss-relic', 'hut'])
        listed = {g['id'] for c in view['checks'] for g in c['goals']}
        self.assertFalse(listed & {'boss-miller', 'boss-king', 'boss-druid'})



class FactTest(unittest.TestCase):
    """Строка под названием цели — то, что знает программа: факты справочника игры и что мешает цели со сроком.
    Автор плана её не пишет."""
    GOALS = [
        {'id': 'relic-a', 'kind': 'quest', 'group': 'Награды', 'title': 'Реликвия А (Relic A)', 'need': 'clearfell', 'random': True},
        {'id': 'relic-b', 'kind': 'quest', 'group': 'Награды', 'title': 'Реликвия Б (Relic B)', 'need': 'grelwood-1', 'random': True,
         'monsters': ['Змеиная соплеменница (Serpent Clan)', 'Шаманка змеелюдов (Serpent Shaman)']},
        {'id': 'medal', 'kind': 'quest', 'group': 'Награды', 'title': 'Медальон (Medallion)', 'need': 'redvale',
         'spot': 'Галерея (The Galleria)', 'handout': 'G1_town',
         'needs': [{'id': 'relic-a', 'title': 'Реликвия А (Relic A)'}, {'id': 'relic-c', 'title': 'Реликвия В (Relic C)'}]},
        {'id': 'points', 'group': 'Награды', 'title': 'Очки', 'need': 'redvale', 'handout': 'G1_5'},
    ]

    def fact(self, gid, marks=(), goals=None):
        _, view, problems = build(RUN_LINES, marks, plan=dict(ROUTE, goals=ROUTE['goals'] + (goals or self.GOALS)))
        self.assertEqual(problems, [])
        return goal(view, gid)['fact']

    def test_facts_of_the_reference(self):
        self.assertEqual(self.fact('relic-a'), 'падает случайно — бить всех')
        # падает не с любых монстров зоны — страница называет, кого бить; по-английски — английскими названиями
        heart = self.fact('relic-b')
        self.assertEqual(heart, 'падает случайно — бить: Змеиная соплеменница (Serpent Clan), Шаманка змеелюдов (Serpent Shaman)')
        import i18n
        self.assertEqual(i18n.to(heart, 'en', i18n.Names('en')), 'drops at random — kill: Serpent Clan, Serpent Shaman')
        # город — словом «в городе», название — как его писал лог; записи, которой в плане нет, не видно взятой
        self.assertEqual(self.fact('medal'), 'где: Галерея (The Galleria) · награду выдают в городе: Лагерь Клирфелл · '
                                             'сначала: Реликвия А (Relic A), Реликвия В (Relic C)')
        self.assertEqual(self.fact('points'), 'награду выдают: G1_5')
        # что нужно раньше — только пока этого нет: реликвия взята — о ней не говорят
        self.assertEqual(self.fact('medal', [('relic-a', 2)]), 'где: Галерея (The Galleria) · награду выдают в городе: Лагерь Клирфелл · '
                                                               'сначала: Реликвия В (Relic C)')

    def test_a_base_that_is_not_in_the_game(self):
        """Базу цели в игре не получить (gone — считает gamedata.with_facts): строка под целью так и говорит, пока предмета нет."""
        goal = {'id': 'boots', 'slot': 'weapon', 'title': 'Сапоги', 'need': 'clearfell'}
        self.assertEqual(self.fact('boots', goals=[dict(goal, gone=True)]), 'Не получить: эта база не падает ни на одном шаге маршрута')
        self.assertIsNone(self.fact('boots', [('boots', 2)], [dict(goal, gone=True)]))             # уже надета
        self.assertIsNone(self.fact('boots', goals=[goal]))

    def test_records_waiting_for_each_other_do_not_loop(self):
        goals = [{'id': 'a', 'kind': 'quest', 'group': 'Награды', 'title': 'А', 'need': 'clearfell', 'needs': [{'id': 'b', 'title': 'Б'}]},
                 {'id': 'b', 'kind': 'quest', 'group': 'Награды', 'title': 'Б', 'need': 'clearfell', 'needs': [{'id': 'a', 'title': 'А'}]}]
        self.assertEqual((self.fact('a', goals=goals), self.fact('b', goals=goals)), ('сначала: Б', 'сначала: А'))

    def test_what_blocks_a_goal_whose_time_has_come(self):
        def fact(need):
            goals = [{'id': 'bow', 'slot': 'weapon', 'title': 'Лук', 'need': need, 'opens': 30}]
            _, view, problems = build(RUN_LINES, plan=dict(ROUTE, goals=goals))
            self.assertEqual(problems, [])
            return goal(view, 'bow')['fact']

        # предмет падает с зоны выше тех, что уже бывают: срок прошёл — цель горит и говорит, с какой зоны ждать
        self.assertEqual(fact('clearfell'), 'с зоны %d' % (30 - core.DROP_ABOVE))
        # срок впереди — цель просто «позже», под названием ничего
        self.assertIsNone(fact('ascension'))

    def test_what_the_game_asks_of_a_late_support_or_skill(self):
        """Гнездо по уровню героя — пока уровня нет; сферу златокузнеца и дух программа проверить не может: они
        названы, пока цель опаздывает. Дух — на уровне камня, который герой может носить сейчас, не ниже
        стартового. Срок впереди — ничего."""
        orb = "Большая сфера златокузнеца (Greater Jeweller's Orb)"

        def facts(hero, start=None):
            skill = {'id': 'skill-x', 'kind': 'skill', 'group': 'Навыки', 'title': 'Умение', 'need': 'clearfell',
                     'spirit': [90, 65, 50, 41]}
            if start:
                skill['gemFrom'] = start
            goals = [skill,
                     {'id': 'sup-hero', 'kind': 'support', 'group': 'Навыки', 'for': 'skill-x', 'title': 'Поддержка 3',
                      'need': 'clearfell', 'socket': {'n': 3, 'hero': hero}},
                     {'id': 'sup-orb', 'kind': 'support', 'group': 'Навыки', 'for': 'skill-x', 'title': 'Поддержка 4',
                      'need': 'clearfell', 'socket': {'n': 4, 'orb': orb}},
                     {'id': 'sup-later', 'kind': 'support', 'group': 'Навыки', 'for': 'skill-x', 'title': 'Поддержка 5',
                      'need': 'ascension', 'socket': {'n': 5, 'hero': 90}}]
            _, view, problems = build(RUN_LINES, plan=dict(ROUTE, goals=ROUTE['goals'] + goals, gemLevels=[0, 3, 6, 10]))
            self.assertEqual(problems, [])
            out = {}

            def walk(x):
                if isinstance(x, dict):
                    if x.get('id') in ('skill-x', 'sup-hero', 'sup-orb', 'sup-later') and 'fact' in x:
                        out.setdefault(x['id'], x['fact'])
                    for v in x.values():
                        walk(v)
                elif isinstance(x, list):
                    for v in x:
                        walk(v)
            walk(view)
            return out

        # герою 3-й уровень: камень он носит до 2-го уровня (65 духа)
        got = facts(36)
        self.assertEqual((got['sup-hero'], got['sup-orb'], got['skill-x']),
                         ('3-е гнездо — с 36 уровня', '4-е гнездо — ' + orb, 'нужно 65 духа'))
        self.assertIsNone(got.get('sup-later'))
        # уровень героя уже есть (3-й) — гнездо открыто, сказать нечего; камень начинается с 3-го уровня — 50 духа
        got = facts(2, start=3)
        self.assertEqual((got['sup-hero'], got['skill-x']), (None, 'нужно 50 духа'))


class StageRespecTest(unittest.TestCase):
    """Перекачка дерева — цель шага, с которого этап действует с другой версией дерева: её не пишет автор, она следует
    из этапов. Отмечает её лог — лишних узлов (взятых, но не из новой версии) не осталось. Шаг позади, а лишнее
    не снято — опаздывает, как любая цель."""
    TAKEN = RUN_LINES + [tree_click('20:41:00', 'spells18', 'Урон чарами'),
                         tree_click('20:41:02', 'intelligence11', 'Характеристика')]

    def respec(self, view, step='redvale'):
        card = next(c for c in view['cards'] if c['id'] == step)
        return next((g for g in card['goals'] if g['id'].startswith('respec:')), None)

    def test_respec_waits_on_the_step_of_its_stage(self):
        _, view, problems = build(self.TAKEN, plan=TREE)
        self.assertEqual(problems, [])
        g = self.respec(view)
        # первая цель шага, с которого этап «После вознесения» действует; раньше этого шага её не ждут
        self.assertEqual(next(c for c in view['cards'] if c['id'] == 'redvale')['goals'][0]['id'], g['id'])
        self.assertEqual((g['title'], g['kind'], g['urgency'], g['auto'], g['locked'], g['fact']),
                         ('Перекачать дерево', 'дерево', 'early', True, True, None))
        # на этом шаге: сколько узлов снять — по логу (общий узел остаётся, лишний один)
        lines = self.TAKEN + RUN_TAIL[:9] + zone('20:49:14', 5, 'G1_5', 'Красная Долина')
        _, view, _ = build(lines, plan=TREE)
        g = self.respec(view)
        self.assertEqual((view['step']['id'], g['urgency'], g['status'], g['fact']), ('redvale', 'due', 0, 'снять 1 узел'))
        self.assertEqual(view['step']['goals'][0]['id'], g['id'])
        # сняли лишнее — сделано, и это видно в журнале; потом герой отошёл от плана — перекачка всё равно была
        lines += [tree_click('20:50:00', 'intelligence11', 'Характеристика', 'unallocated')]
        _, view, _ = build(lines, plan=TREE)
        self.assertEqual((self.respec(view)['urgency'], self.respec(view)['fact']), ('done', None))
        self.assertIn('Дерево перекачано: этап «После вознесения»', [h['text'] for h in view['history']])
        _, view, _ = build(lines + [tree_click('20:51:00', 'other7', 'Чужой узел')], plan=TREE)
        self.assertEqual((self.respec(view)['urgency'], view['tree']['extra']), ('done', 1))

    def test_respec_not_done_is_late_after_its_step(self):
        lines = (self.TAKEN + RUN_TAIL[:9] + zone('20:49:14', 5, 'G1_5', 'Красная Долина')
                 + zone('21:20:14', 4, 'G1_4', 'Грельвуд', 3))
        _, view, _ = build(lines, plan=TREE)
        g = self.respec(view)
        self.assertEqual((view['step']['id'], g['urgency'], g['late'], g['fact']), ('grelwood-2', 'overdue', 1, 'снять 1 узел'))
        self.assertIn(g['id'], [v['id'] for v in view['overdue']])
        self.assertFalse(g['place'])          # не привязана к карте: в «Опаздываю», а не в «Пропущено»
        self.assertNotIn(g['id'], [v['id'] for v in view['missed']])

    def test_a_later_stage_takes_over_the_respec(self):
        """Следующий этап со своей перекачкой начался — прежняя, так и не сделанная, больше не нужна: не горит."""
        stages = TREE['stages'] + [{'id': 'maps', 'from': 'tangle', 'name': 'Карты', 'tree': 'last'}]
        tree = {'phases': TREE['tree']['phases'] + [{'id': 'last', 'name': 'Карты', 'nodes': [{'id': 'minion1', 'name': 'Урон приспешников'}]}]}
        plan = dict(TREE, stages=stages, tree=tree)
        lines = (self.TAKEN + RUN_TAIL[:9] + zone('20:49:14', 5, 'G1_5', 'Красная Долина')
                 + zone('21:20:14', 4, 'G1_4', 'Грельвуд', 3) + zone('21:20:41', 6, 'G1_6', 'Мрачные заросли', 9))
        _, view, _ = build(lines, plan=plan)
        old, new = self.respec(view), self.respec(view, 'tangle')
        self.assertEqual((view['step']['id'], old['urgency'], new['urgency'], new['fact']),
                         ('tangle', 'expired', 'due', 'снять 2 узла'))

    def test_no_respec_when_the_new_version_keeps_every_node(self):
        tree = {'phases': [TREE['tree']['phases'][0], dict(TREE['tree']['phases'][0], id='minions', name='Шире',
                                                            nodes=TREE['tree']['phases'][0]['nodes'] + [{'id': 'minion1', 'name': 'Урон приспешников'}])]}
        _, view, _ = build(self.TAKEN, plan=dict(TREE, tree=tree))
        self.assertIsNone(self.respec(view))
        # и этапа без своей версии дерева — тоже: он действует с деревом прежнего
        stages = [TREE['stages'][0], {'id': 'after', 'from': 'redvale', 'name': 'После'}]
        _, view, _ = build(self.TAKEN, plan=dict(TREE, stages=stages))
        self.assertIsNone(self.respec(view))


class AscensionGoalTest(unittest.TestCase):
    """Восхождение — одна запись справочника (вид ascension), её ставят на шаги, где берут очки Восхождения. Какое оно
    по счёту, говорит порядок маршрута: номер (ascend) и название считает программа. Отмечает его лог: каждая ступень
    испытания даёт два очка Восхождения, и N-е восхождение есть, когда взят первый его узел. Раньше шага его не ждут."""
    ASC = {'kind': 'ascension', 'title': 'Восхождение (Ascendancy)', 'group': 'Восхождение', 'levels': [22, 38, 60, 75],
           'zones': ['G2_13', 'G3_10']}
    PLAN = dict(ROUTE, goals=ROUTE['goals'] + [dict(ASC, id='asc-b', need='ascension'), dict(ASC, id='asc-a', need='ascension')])

    def test_the_log_marks_each_ascension(self):
        _, view, problems = build(RUN_LINES, plan=self.PLAN)
        self.assertEqual(problems, [])
        # на одном шаге — по порядку записи: первое, второе
        one, two = goal(view, 'asc-b'), goal(view, 'asc-a')
        self.assertEqual((one['title'], two['title']), ('Первое восхождение', 'Второе восхождение'))
        self.assertEqual((one['kind'], one['urgency'], one['auto'], one['locked']), ('восхождение', 'early', True, True))
        node = lambda t, name: ascend(t, 'AscendancySorceress3' + name)
        _, view, _ = build(RUN_LINES + [node('20:41:00', 'Small1')], plan=self.PLAN)
        self.assertEqual((goal(view, 'asc-b')['urgency'], goal(view, 'asc-a')['status']), ('done', 0))
        _, view, _ = build(RUN_LINES + [node('20:41:00', 'Small1'), node('20:41:01', 'Small2'), node('21:00:00', 'Notable3')],
                           plan=self.PLAN)
        self.assertEqual([goal(view, g)['urgency'] for g in ('asc-b', 'asc-a')], ['done', 'done'])
        self.assertIn('Восхождение получено: 2-е', [h['text'] for h in view['history']])

    def test_the_number_follows_the_route(self):
        """Номер — по порядку шагов, а не записей: восхождение раньше по маршруту — первое, даже записанное вторым;
        сверх четырёх — так и названо."""
        goals = [dict(self.ASC, id='late', need='ascension'), dict(self.ASC, id='early', need='redvale')]
        plan, problems = core.norm_plan(dict(ROUTE, goals=goals))
        by = {g['id']: (g['ascend'], g['title']) for g in plan['goals']}
        self.assertEqual((problems, by), ([], {'early': (1, 'Первое восхождение'), 'late': (2, 'Второе восхождение')}))
        plan, _ = core.norm_plan(dict(ROUTE, goals=[dict(self.ASC, id='a%d' % k, need='ascension') for k in range(5)]))
        self.assertEqual([(g['ascend'], g['title']) for g in plan['goals']][-1], (5, 'Восхождение сверх четырёх'))


# Зоны внутри другой боевой зоны (gamedata.side_areas): Глубины бездны, Руины ваал и Храм Атзири.
SIDE = frozenset({'Abyss_Depths2', 'IncursionHub', 'IncursionTemple'})


def hosted(lines, side=SIDE):
    """Забег, как его собирает программа: заход в зону внутри другой помнит зону входа (server._apply → with_host)."""
    parser, run = core.LogParser(), core.Run()
    for line in lines:
        for ev in parser.feed(line):
            if ev['type'] == 'start':
                run = core.Run(core.run_id(ev['ts']), ev['ts'])
            else:
                run.events.append(core.with_host(ev, run.events, side))
    return run


class SideAreaTest(unittest.TestCase):
    """Глубины бездны — продолжение карты, а не уход с неё (их наблюдение 2026-11-27: в Глубинах на Нгакану окно над игрой
    пропало и вернулось после выхода, а время ушло в «вне маршрута»)."""

    DEPTHS = RUN_LINES + RUN_TAIL + zone('21:30:00', 7, 'Abyss_Depths2', 'Глубины Бездны', 77)

    def test_depths_are_the_zone_they_were_entered_from(self):
        plan, _ = core.norm_plan(ROUTE)
        run = hosted(self.DEPTHS)
        depths = run.events[-1]
        self.assertEqual((depths['code'], depths['host'], depths['hostSeed']), ('Abyss_Depths2', 'G1_6', '9'))
        ts = core.line_ts('%s 21:34:00 x' % DAY)
        view = core.derive(plan, run, ts)
        self.assertEqual((view['step']['id'], view['beyond'], view['onStep'], view['time']['out']),
                         ('tangle', False, True, False))
        # своё название и уровень зона сохраняет: шапка говорит, где герой на самом деле; и свой код — рядом с кодом зоны входа
        self.assertEqual((view['zone']['name'], view['zone']['level']), ('Глубины Бездны', 7))
        self.assertEqual((view['zone']['code'], view['zone']['side']), ('G1_6', 'Abyss_Depths2'))
        self.assertNotIn('side', core.derive(plan, hosted(RUN_LINES), ts)['zone'])
        spans = core.step_spans(plan, run.events, run.hold, run.started, view['posLog'], ts)
        last = spans['pieces'][-1]
        self.assertEqual((last['step'], last['kind'], last['name'], last['dur']), (5, 'zone', 'Глубины Бездны', 240))
        # без памяти о зоне входа (прежняя программа) — зона, которой в плане нет: план позади, время вне маршрута
        old = hosted(self.DEPTHS, side=())
        view = core.derive(plan, old, ts)
        self.assertEqual((view['beyond'], view['time']['out']), (True, True))

    def test_the_way_in_is_kept_through_town_a_game_exit_and_a_second_room(self):
        # портал в город и обратно, выход из игры и возврат прямо в Глубины — зона входа та же
        lines = (self.DEPTHS + zone('21:32:00', 15, 'G1_town', 'Лагерь Клирфелл')
                 + zone('21:33:00', 7, 'Abyss_Depths2', 'Глубины Бездны', 77)
                 + ['%s 21:34:00 1000 abcd [INFO Client 1] Closing game gracefully' % DAY]
                 + zone('21:40:00', 7, 'Abyss_Depths2', 'Глубины Бездны', 77))
        run = hosted(lines)
        self.assertEqual([e.get('host') for e in run.events if e['type'] == 'zone'][-4:], ['G1_6', None, 'G1_6', 'G1_6'])
        # Руины ваал, из них Храм Атзири: зона входа обоих — карта, где стоял маяк
        run = hosted(RUN_LINES + zone('20:41:00', 5, 'IncursionHub', 'Руины ваал', 5)
                     + zone('20:43:00', 5, 'IncursionTemple', 'Храм Атзири', 6)
                     + zone('20:50:00', 5, 'IncursionHub', 'Руины ваал', 5))
        self.assertEqual([(e['code'], e.get('host')) for e in run.events if e['type'] == 'zone'][-3:],
                         [('IncursionHub', 'G1_4'), ('IncursionTemple', 'G1_4'), ('IncursionHub', 'G1_4')])
        # первой зоны входа нет — событие как есть
        self.assertNotIn('host', core.with_host({'type': 'zone', 'code': 'Abyss_Depths2'}, [], SIDE))

    def test_a_side_zone_the_plan_names_is_a_step_of_its_own(self):
        steps = ROUTE['steps'][:6] + [{'id': 'depths', 'zone': 'Abyss_Depths2', 'name': 'Глубины бездны'}]
        plan, problems = core.norm_plan(dict(ROUTE, steps=steps, goals=ROUTE['goals'][:2]))
        view = core.derive(plan, hosted(self.DEPTHS), core.line_ts('%s 21:34:00 x' % DAY))
        self.assertEqual((problems, view['step']['id'], view['beyond']), ([], 'depths', False))

    def test_quitting_in_the_depths_drops_the_attempt_at_the_map(self):
        # вышел из игры в Глубинах, вернулся на карту уже в новую копию — карту пришлось начать заново
        quit_ = (self.DEPTHS + ['%s 21:34:00 1000 abcd [INFO Client 1] Closing game gracefully' % DAY]
                 + zone('21:40:00', 15, 'G1_town', 'Лагерь Клирфелл') + zone('21:41:00', 6, 'G1_6', 'Мрачные заросли', 10))
        run = hosted(quit_)
        end = core.line_ts('%s 21:45:00 x' % DAY)
        self.assertEqual(core.restarts(run.events, [], run.started, end)['G1_6']['again'], 1)
        self.assertNotIn('Abyss_Depths2', core.restarts(run.events, [], run.started, end))
        # вернулся прямо в Глубины (та же копия) — попытка не прервана
        back = self.DEPTHS + ['%s 21:34:00 1000 abcd [INFO Client 1] Closing game gracefully' % DAY] + zone(
            '21:40:00', 7, 'Abyss_Depths2', 'Глубины Бездны', 77) + zone('21:42:00', 6, 'G1_6', 'Мрачные заросли', 9)
        run = hosted(back)
        self.assertEqual(core.restarts(run.events, [], run.started, end)['G1_6']['again'], 0)

    def test_the_depths_do_not_open_a_map_stage_by_their_level(self):
        # Глубины на уровень выше своей карты: этап «Карты 6–10» с 70-го уровня от них не наступает
        steps = [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'},
                 {'id': 'maps', 'zone': 'G_Endgame_Town', 'name': 'Выход на карты'},
                 {'id': 'maps-65', 'level': 65, 'name': 'Карты 1–5'},
                 {'id': 'maps-70', 'level': 70, 'name': 'Карты 6–10'}]
        plan, _ = core.norm_plan(dict(PLAN, steps=steps, goals=[]))
        lines = (zone('20:00:00', 1, 'G1_1', 'Берег реки') + zone('21:10:00', 65, 'G_Endgame_Town', 'Убежище в зиккурате')
                 + zone('21:20:00', 69, 'MapSteppe', 'Степь', 3) + zone('21:30:00', 70, 'Abyss_Depths2', 'Глубины Бездны', 4))
        view = core.derive(plan, hosted(lines), 0)
        self.assertEqual((view['step']['id'], view['onStep'], view['beyond']), ('maps-65', True, False))

    def test_which_zones_sit_inside_another(self):
        import gamedata
        cat = {'areas': {'G1_town': {'level': 15, 'town': True, 'parent': None, 'links': ['G1_1']},
                         'G1_1': {'level': 1, 'town': False, 'parent': 'G1_town', 'links': ['G1_town']},
                         'Abyss_Depths2': {'level': 22, 'town': False, 'parent': None, 'links': []},
                         'IncursionHub': {'level': 2, 'town': False, 'parent': None, 'links': []},
                         # «Руины ваал» на картах: город вписан, как у карты и у «Колодца душ», а входят в них с карты
                         'IncursionHubEndgame': {'level': 65, 'town': False, 'parent': 'G_Endgame_Town', 'links': []},
                         'MapSteppe': {'level': 65, 'town': False, 'parent': 'G_Endgame_Town', 'links': []},
                         'Abyss_Pinnacle': {'level': 79, 'town': False, 'parent': 'G_Endgame_Town', 'links': []},
                         'HideoutShoreline': {'level': 65, 'town': False, 'parent': None, 'links': []},
                         'G1_WorldMap': {'level': 0, 'town': False, 'parent': None, 'links': []}}}
        self.assertEqual(gamedata.side_areas(cat), {'Abyss_Depths2', 'IncursionHub', 'IncursionHubEndgame'})
        self.assertEqual(gamedata.side_areas(None), frozenset())


if __name__ == '__main__':
    unittest.main()
