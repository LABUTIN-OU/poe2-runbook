# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Ошибки автора плана на языке страницы. Проверка языка (lang_pages.py) шлёт программе неверные правки, неверные файлы и план, в котором
автор ошибся (hostile.wrong_edits, wrong_files, wreck), и читает, что та отвечает. Здесь — что так вызвана каждая фраза отказа и
«Проверки билда», что проверка судит эти строки верно и что неверное, которое программа вдруг приняла, она не пропустит.

Запуск: python -m unittest planner.test_author_mistakes
"""
import ast
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bossdanger  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import hostile  # noqa: E402
import hostile_pages as hp  # noqa: E402
import i18n  # noqa: E402
import itemtext  # noqa: E402
import landmarks  # noqa: E402
import lang_pages as lp  # noqa: E402
import planguard  # noqa: E402
import planlib  # noqa: E402
import test_hostile  # noqa: E402
import test_page_ready as pages  # noqa: E402
import treeplan  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CATALOG = ROOT / 'catalog' / 'data'

# Где программа говорит автору, что не так: в модуле — все функции или только названные.
SAYS = {'routeplan': None, 'treeplan': None, 'buildplan': None, 'buildcheck': None, 'planguard': None, 'attrneed': None,
        'landmarks': ('resolve',), 'planlib': ('parse_bundle',), 'gamedata': ('stat_defs',), 'hands': ('words',),
        'core': ('norm_plan', 'norm_stages', 'gem_ladders'),
        'server': ('App.save_build', 'App.save_plan', 'App.save_page', 'App.tree_section', 'App.check_page', 'App.import_plan'),
        'faults': ('why',)}
# Чего из этого неверная правка не вызовет, и почему. Новой фразе здесь не место, пока её можно вызвать: её вызывают в hostile.
BY_HAND = 'так бывает с файлом, который записала не программа: ни файл с этим, ни правку она не примет'
PLACES = 'слоты — места игры: правку с ними программа отклоняет раньше'
ONE_FILE = 'у плана из библиотеки маршрут и билд всегда отдельно'
TWICE = 'повтор программа убирает до проверки (gamedata.same_stats)'
OURS = 'это файлы программы, а не автора'
WORN = 'так отвечает окно предмета о том, что надето: в плане у каждой руки свои классы'
FAULT = 'это о диске, файле на нём и самой программе, а не о том, что прислали (test_refusals)'
FUNCTIONS = {'routeplan.splice_steps': BY_HAND, 'treeplan.splice': BY_HAND, 'buildplan.splice': BY_HAND, 'buildplan.splice_value': BY_HAND,
             'buildplan.splice_goals': BY_HAND, 'buildplan._goal_chunks': BY_HAND, 'buildplan.check_slots': PLACES, 'buildplan.check_wear': PLACES,
             'buildplan.prop_choices': 'подпись в списке свойств, а не отказ', 'treeplan.check': 'версии страница шлёт в check_all'}
PHRASES = {
    **dict.fromkeys((
        '«%s»: doneOn бывает только find или equip', 'Шаг «%s» записан дважды', 'Цель «%s» записана дважды', 'Этап «%s» записан дважды',
        '%s, версия «%s»: узел «%s» записан дважды', 'Слот «%s»: classes — список классов предметов, как их пишет игра',
        'Цель «%s»: icon — имя картинки вида item-…, type-…, art-… или uniq-…', 'Цель «%s»: node — id узла дерева, как в логе игры',
        'Этап «%s»: stats — список статов (id из таблицы статов данных игры)', 'Этап «%s»: свой список слота «%s» записан не так',
        'Этапы билда: у записи нет id', 'Раздел %s больше не читается: %s — параметр этапа билда (stages)', 'статы', 'база защиты',
        'Шаг «%s»: поле kit больше не читается — срок у каждой цели свой (use, until)',
        'Шаг «%s»: поле stretch больше не читается — отрезок задаёт этап билда (stages)',
        'Поле kit у целей больше не читается (%d): срок у каждой цели свой — use и until',
        'Раздел kits больше не читается: с какого шага и по какой предмет или камень в ходу, говорит сама цель (use, until), что это за '
        'предмет — её поле gear'), BY_HAND),
    **dict.fromkeys((
        'название, герой и свои статы правятся только у плана из частей (маршрут, билд, личное)',
        '%s правятся только у плана из частей (маршрут, билд, личное)', 'слоты и цели', 'цели',
        'деревья правятся только у плана из частей (маршрут, билд)', 'маршрут правится только у плана из частей (маршрут, билд)',
        'библиотеки планов нет: программа запущена с одним планом'), ONE_FILE),
    **dict.fromkeys(('этап «%s»: стат «%s» записан дважды', 'этап «%s», свой список слота «%s»: стат «%s» записан дважды',
                     'Этап «%s»: стат «%s» записан дважды', 'Этап «%s», свой список слота «%s»: стат «%s» записан дважды'), TWICE),
    **dict.fromkeys(('герой: нет данных дерева (planner/static/tree.json) — выбрать класс не из чего', 'нет каталога данных игры',
                     'нет данных дерева (planner/static/%s.json)'), OURS),
    **dict.fromkeys(('уйдёт: %s', '%s во вторую руку не надеть', '%s в основную руку не надеть', '«%s» пусто — игра наденет туда', 'уже надет: «%s»',
                     '%s — только не уникальные', 'правила рук для «%s» нет — проверьте в игре'), WORN),
    **dict.fromkeys(('файл записан не в UTF-8', 'на диске нет места', 'нет файла или папки «%s»', 'Windows ответила ошибкой — подробности в журнале программы',
                     'ошибка программы — подробности в журнале программы'), FAULT),
    '%s и %s вместе не носят': 'так отвечает правило о когтях, а их в игре пока нет',
    'нечего записывать: нет ни одного раздела билда': 'пустую правку отклоняет сервер, своими словами',
    'цель «%s»: у слота нет периода %s': 'периоды были у слотов прежнего вида, программа переводит их сама',
    'с самого начала': 'о том же периоде',
    'Этап «%s» не назвал версию дерева — до первого этапа с деревом атрибуты считаются без него': 'только об этапах прежнего вида',
    'Этапы билда: у одних список статов группами, у других — прежним списком или его нет; у каждого этапа нужен свой список':
        'этапы прежнего вида программа переводит сама, когда читает план',
    'Умение «%s»: нет таблицы gemLevels': 'в том же плане названо другое: таблица есть, но короткая',
    'Шаг «%s»: фильтра «%s» нет в игре': 'какие фильтры у игрока есть, говорит только лог игры',
    'плана «%s» нет': 'план страница называет из своего списка', 'план не читается': 'файл проверку прошёл, а план из него не собрался: сбой, а не ошибка',
    'присланный план только для просмотра — чтобы его менять, сделайте свой план на его основе': 'записывать такой план страница не предлагает',
    '%s — до %d': 'сколько ячеек даёт уникальный предмет: это не ошибка'}


def said_by(module):
    """{фраза: функции модуля, где она стоит}: первое слово i18n.tr и формы i18n.plural."""
    out = {}

    def walk(node, name):
        for x in ast.iter_child_nodes(node):
            here = '.'.join(filter(None, (name, x.name))) if isinstance(x, (ast.FunctionDef, ast.ClassDef)) else name
            if isinstance(x, ast.Call) and getattr(x.func, 'id', getattr(x.func, 'attr', '')) in ('tr', 'plural'):
                for text in (a.value for a in x.args if isinstance(a, ast.Constant) and isinstance(a.value, str)):
                    out.setdefault(text, set()).add(here)
            walk(x, here)
    walk(ast.parse((HERE / (module + '.py')).read_text(encoding='utf-8')), '')
    return out


def field_names():
    """Имена полей файла плана (схема planguard) и события шага."""
    out, todo = {'groups', *core.STEP_EVENTS}, [planguard.ROUTE, planguard.BUILD]
    while todo:
        check = todo.pop()
        fields = getattr(check, 'fields', {})
        out.update(fields)
        todo += [*fields.values(), *getattr(check, 'kinds', ()), *(getattr(check, x) for x in ('item', 'value') if hasattr(check, x))]
    return out


def file_words(texts, known):
    """{(фраза, номер подстановки)}: где в текстах программы стоят слова файла плана — known (поля, события, id), место в файле из них
    («steps[0].id») или «NaN»."""
    out = set()
    for text in texts:
        args = text.args[0] if text.kind == 'mod' else ()
        for i, x in enumerate(args if isinstance(args, tuple) else (args,)):
            words = [y for y in re.split(r'(?:\[\d+\])?(?:\.|, |$)', str(x)) if y]
            if words and (words[0] in ('NaN', 'Infinity', '-Infinity') or all(y in known for y in words)):
                out.add((text.key, i))
    return out


def world():
    """Каталог, справочник игры и данные деревьев — из чего hostile собирает неверное."""
    return (gamedata.load(CATALOG), landmarks.load(ROOT / 'knowledge' / 'landmarks.json')[0],
            {k: treeplan.load_geo(HERE / 'static' / (k + '.json')) for k in ('tree', 'atlas', 'ascendancy')})


@unittest.skipUnless((CATALOG / 'current.txt').is_file(), 'каталог данных игры не собран')
class SaidTest(test_hostile.Library):
    """Что программа отвечает на неверное: сервер настоящий, страниц нет."""

    def files(self):
        return {str(p.relative_to(self.plans)): p.read_bytes() for p in self.plans.rglob('*') if p.is_file()}

    def trial(self):
        """Проверка, чьи неверные правки идут плану библиотеки: (она, id плана)."""
        plan = planlib.scan(self.plans)[0]['id']
        trial = lp.Trial(0, self.root, ROOT, None)
        trial.wrong, trial.mine.copy = {'plan': plan}, plan
        return trial, plan

    def test_every_phrase_is_said(self):
        cat, marks, geos = world()
        app, before, heard = self.start(), self.files(), []
        app.answer = lambda res, lang=None: res         # ответ — до перевода на язык страницы: в нём видно, из каких он фраз
        wrong = hostile.wrong_edits(self.route, self.build, app.catalog, marks, geos)

        def named(what, aside, texts):
            """Отказ получен — и о самой ли он правке."""
            keys = hostile.phrases(texts)
            self.assertTrue(texts and keys, what)
            self.assertEqual({k for k, key in hostile.ASIDE.items() if key in keys}, {aside} - {''}, what)
            heard.append(texts)
        for i, (aside, draft) in enumerate(wrong['save']):
            ok, got = app.save_page('', dict({'stamp': app.plan_stamp()}, **draft))
            self.assertFalse(ok, 'правка %d: %s' % (i, sorted(draft)))
            named('правка %d' % i, aside, got['problems'])
        with self.trial()[0].jammed('refuse'):
            named('правка мимо диска', 'disk', app.save_page('', {'stamp': app.plan_stamp(), 'title': 'Zz'})[1]['problems'])
        for i, (aside, draft) in enumerate(wrong['check']):
            got = app.check_page(draft)['findings']
            named('проверка %d' % i, aside, [x['text'] for x in got])
            heard.append(got)       # и пояснения: страница показывает их под замечанием
        for i, text in enumerate(hostile.wrong_files()):
            got = app.import_plan({'import': json.loads(text)})
            self.assertFalse(got['ok'], text[:200])
            named('файл %d' % i, '', got['problems'])
        self.assertEqual(self.files(), before)          # ничего из неверного в план не попало
        # план с ошибками — принят, и ошибки названы: разделами «Проверки билда» и словами самого плана
        self.tearDown()
        with mock.patch.object(hostile, 'base', lambda: hostile.wreck(cat, marks, geos)):
            self.setUp()
        app = self.start()
        heard.append([app.plan_problems, app.plan, app.check_page({})['findings']])
        said = hostile.phrases(heard)

        # слова файла программа называет только в этих местах — там проверка их и прощает
        words = field_names() | set(marks) | {x for x in lp.strings([wrong, *hostile.base()]) if re.fullmatch('[a-z][a-z0-9-]+', x)
                                              and not lp.RE_MARK.fullmatch(x)}
        self.assertEqual(file_words((x for x in hostile.texts(heard) if x.key), words), {(key, i) for key, holes in lp.Quoted.FILE.items() for i in holes},
                         'слова файла плана стоят в ответах не там, где их прощает проверка языка: поправьте lang_pages.Quoted.FILE')

        silent, lost, known = {}, [], set()
        for module, only in SAYS.items():
            rows = said_by(module)
            self.assertLessEqual(set(only or ()), {f.partition('.<')[0] for fs in rows.values() for f in fs}, module)
            for text, functions in rows.items():
                here = {f for f in functions if only is None or any(f == x or f.startswith(x + '.') for x in only)}
                known |= {'%s.%s' % (module, f) for f in here} | ({text} if here else set())
                if text not in said and text not in PHRASES and {'%s.%s' % (module, f) for f in here} - set(FUNCTIONS):
                    silent[text] = ', '.join('%s.%s' % (module, f) for f in sorted(here))
        lost += [x for x in (*FUNCTIONS, *PHRASES) if x not in known]
        self.assertEqual(silent, {}, 'этих фраз проверка языка не видит: вызовите их в hostile (wrong_edits — правка, wrong_files — файл, '
                                     'wreck — план, где автор ошибся), а если вызвать нельзя — назовите причину в PHRASES')
        self.assertEqual(lost, [], 'этих функций и фраз в программе больше нет: уберите их из FUNCTIONS и PHRASES')
        self.assertEqual([x for x in PHRASES if x in said], [], 'эти фразы уже вызваны: причина в PHRASES им не нужна')

    def test_the_disk_that_does_not_write(self):
        """Диск не даёт записать план: программа отказывает своими словами, прежний план цел, и после проверки места записи свободны."""
        trial, plan = self.trial()
        (self.root / 'server.log').touch()
        busy = 'нет доступа к «%s» — занято другой программой или не хватает прав'
        path = planlib.manifest_path(self.plans, plan)
        for kind, name in (('refuse', 'build.json'), ('files', planlib.MANIFEST)):
            if kind == 'files':                 # новой версией файл заменяет только присланный план
                planlib.write_manifest(path, dict(json.loads(path.read_text(encoding='utf-8')), received={'file': '', 'at': planlib.stamp_text()}))
            app, before = self.start(), self.files()
            with trial.jammed(kind), contextlib.redirect_stdout(io.StringIO()) as journal:
                self.assertEqual([p.name for p in self.plans.rglob('*.tmp')], [name + '.tmp'], kind)
                got = app.save_plan('', {'title': 'Zz'}) if kind == 'refuse' else app.import_plan(
                    {'import': hostile.bundle(self.route, dict(self.build, title='Zz'), self.groups), 'replace': plan})
            self.assertEqual((got['ok'], [str(x) for x in got['problems']]), (False, [
                'план не записан: ' + busy % name] if kind == 'refuse' else [
                'план не добавлен: ' + busy % name,
                'прежнюю версию плана вернуть не удалось: %s. Её копия — в папке backup/plans/%s' % (busy % name, plan)]))
            self.assertIn(hostile.ASIDE['disk' if kind == 'refuse' else 'back'], hostile.phrases(got['problems']))
            self.assertEqual((self.files(), list(self.plans.rglob('*.tmp'))), (before, []), kind)
            # что сказала Windows, программа пишет в журнал: для проверки страниц это сбой, и только этот она знает как свой
            (self.root / 'server.log').write_text(journal.getvalue(), encoding='utf-8')
            with contextlib.redirect_stdout(io.StringIO()):
                failed = hp.failures(self.root)
                self.assertEqual((len(failed), hp.failures(self.root, trial.meant())), (1 if kind == 'refuse' else 2, []), failed)
                self.assertTrue(all('PermissionError' in x for x in failed), failed)
                self.assertTrue(hp.failures(self.root, lp.Trial(0, self.root, ROOT, None).meant()), 'чужой сбой своим не считается')


class JudgeTest(unittest.TestCase):
    """Что в ответе программы об ошибке — слово не на том языке, а что нет."""

    @classmethod
    def setUpClass(cls):
        if not (CATALOG / 'current.txt').is_file():
            raise unittest.SkipTest('каталог данных игры не собран')
        cls.cat = gamedata.load(CATALOG)
        cls.geos = [json.loads((HERE / 'static' / f).read_text(encoding='utf-8')) for f in ('tree.json', 'atlas.json', 'ascendancy.json')]

    def found(self, text, lang, names, **more):
        return [x['word'] for x in lp.wrong_words({'text': text}, lang, names, **more)]

    def test_words_of_the_plan_file(self):
        """Отказ называет поля, события и id файла на своих местах во фразе, а «Normal, Magic» стоят в ней самой: там они верны на любом языке.
        Перед фразой, за ней, на другом её месте и сами по себе — нет."""
        rare = next(x for x in i18n.table('de')['texts'] if 'Normal, Magic' in x and '«%s»' in x)
        for lang in ('ru', 'de', 'ja'):
            names, quoted = lp.game_names(self.cat, lang, self.geos), lp.Quoted(lang)

            def judge(text, want, **more):
                self.assertEqual(sorted(set(self.found(text, lang, names, quoted=quoted, **more))), want, (lang, text, more))
            line, wrong = lp.RE_HOLE.sub('Zz', lp.phrase(lang, rare)), 'Spark' if lang == 'ru' else 'Magic'     # «Magic» по-русски пишет и программа
            self.assertIn('Magic', line)
            judge(line, [])
            judge('%s; %s' % (line, line), [])
            judge('%s · %s' % (line, wrong), [wrong])
            judge('%s · %s' % (wrong, line), [wrong])
            judge('12% → NaN%', ['NaN'])
            # путь к файлу — не слова, и название из плана («58» — имя шага) его не режет: вырезанное дважды, оно оставило бы между
            # собой кусок имени папки. А слово рядом с путём — в счёт
            path = r"Zz: 'C:\\Temp\\pages-58mnn58jo\\plans\\qz\\build.json.tmp'"
            for more in ({}, {'own': {'58'}}, {'people': ('58',)}):
                judge(path, [], **more)
                judge(path + ' · ' + wrong, [wrong], **more)
            if lang == 'de':                    # чужое слово видно только на странице с другим письмом
                continue
            judge('zzUnknown', ['zzUnknown'])
            # слова файла, а не программы, и слова Windows и Python: странице о сбое говорит faults.why
            for text in ('need level', '[Errno 13] Permission denied', '[WinError 5] Access is denied', 'Expecting value: line 1 column 12 (char 11)',
                         'RuntimeError'):
                self.assertTrue(self.found('%s: %s' % (lp.phrase(lang, 'план не создан: %s').replace('%s', ''), text), lang, names, quoted=quoted), (lang, text))
            for key, holes in lp.Quoted.FILE.items():
                word = 'NaN' if key in lp.Quoted.NUMBER else 'zzUnknown[0].zzUnknown'
                n, parts = len(lp.RE_HOLE.findall(key)), lp.RE_HOLE.split(lp.phrase(lang, key))
                said = lambda at: ''.join(x for i, x in enumerate(parts) for x in (([word] if i - 1 in at else ['5']) if i else []) + [x])     # noqa: E731, B023
                self.assertEqual(len(parts), n + 1, (lang, key))
                judge(said(holes), [])
                judge('%s; %s' % (said(()), said(holes)), [])
                for i in set(range(n)) - set(holes):
                    self.assertTrue(self.found(said((i,)), lang, names, quoted=quoted), (lang, key, i))
                for text in ('%s · %s', '%s: %s'):
                    self.assertTrue(self.found(text % (word, said(holes)), lang, names, quoted=quoted), (lang, key, text))
                self.assertTrue(self.found('%s · %s' % (said(holes), word), lang, names, quoted=quoted), (lang, key))

    def test_answer_that_is_not_a_refusal(self):
        """Программа приняла неверное, упала на нём, отказала не о том, или отказа на странице не видно — вид не прочитан."""
        for lang in ('ru', 'ja'):
            aside = {k: lp.RE_HOLE.sub("'need'", lp.phrase(lang, key)) for k, key in hostile.ASIDE.items()}
            told = lambda **more: dict({'what': 'правка 1', 'aside': '', 'ok': False, 'said': ['Zz: Qz'], 'lost': []}, **more)     # noqa: E731
            for got, why in [(told(), ''), (told(ok=True), 'отказа нет'), (told(said=[]), 'отказа нет'), (told(lost=['Zz: Qz']), 'на странице нет отказа: Zz: Qz'),
                             *((told(aside=k, said=['Zz: Qz', x]), '') for k, x in aside.items()),
                             *((told(aside=k), 'отказ не о том: Zz: Qz') for k in aside),
                             *((told(said=[x]), 'отказ не о том: ' + x) for x in aside.values())]:
                for rows in ([got], [told(), got]):
                    self.assertEqual(lp.missed('refuse', {'told': rows}, lang), why and 'правка 1 — ' + why, (lang, got))
            self.assertEqual([lp.missed(x, {}, lang) for x in (*lp.WRONG, 'play')], ['неверного программе не прислали'] * 2 + [''])

    def test_file_that_was_accepted(self):
        """Программа перестала отклонять какие-то файлы: самый короткий из них остаётся в наборе, и на него проверка отказа не дождётся."""
        real, usual = planlib.parse_bundle, hostile.wrong_files()

        def lax(data):
            try:
                real(data)
            except ValueError as e:
                if 'записано не так' not in str(e):
                    raise

        def taken(text):
            with contextlib.suppress(ValueError, TypeError):
                lax(json.loads(text))
                return True
        self.assertTrue(any(map(taken, usual)))
        with mock.patch.object(planlib, 'parse_bundle', lax):
            self.assertEqual(len([x for x in hostile.wrong_files() if taken(x)]), 1)

    def test_thing_that_left_the_game(self):
        """Вещи, которую называет план с ошибками или копия, в данных игры больше нет: проверка говорит, какой, а не зовёт её по-английски."""
        marks, trees = world()[1:]
        for part, name in (('bases', 'Runeforged Grasping Mail'), ('gems', 'Spark')):
            cat = dict(self.cat, **{part: {k: v for k, v in self.cat[part].items() if v['name'] != name}})
            with self.assertRaisesRegex(LookupError, name):
                hostile.wreck(cat, marks, trees)
        with self.assertRaisesRegex(LookupError, 'Spark'):
            lp.CUT['cut-skill'](itemtext.Client(cat, 'ru'))

    def test_view_that_shows_something_else(self):
        """На виде нет фразы, ради которой он открыт, — вид не прочитан: у каждого вида плана с ошибками и у каждого своего ответа окна F2."""
        self.assertEqual(set(lp.SIGN), {v[0] for deed, scene in lp.SCENES for v in scene if deed == 'wreck'} | {'ov=answer:' + x for x in lp.CUT})
        for lang in ('ru', 'de', 'ja'):
            for name, key in lp.SIGN.items():
                line = lp.RE_HOLE.sub('Zz', lp.phrase(lang, key))
                self.assertEqual(lp.missed(name, {'text': 'Qz\n%s\nQz' % line}, lang), '', (lang, name))
                self.assertEqual(lp.missed(name, {'text': 'Qz', 'before': {'attrs': [line]}}, lang), '', (lang, name))
                self.assertIn('нет фразы', lp.missed(name, {'text': 'Qz\n' + line[:-2]}, lang), (lang, name))

    def test_class_with_a_word_of_the_client(self):
        """Класс, чей id — не слово, программа зовёт словом английского клиента: «Ловушки (Trap)». Пара верна, а рядом с именем другого
        класса и само по себе это слово — в счёт; по-русски его пишет и автор плана."""
        judged = set()
        for lang in ('ru', 'de', 'ja', 'th'):
            names, classes = lp.game_names(self.cat, lang, self.geos), self.cat['lang'][lang]['classes']
            for local, code in classes.items():
                word = gamedata.class_codes(self.cat).get(code)
                if not word or word == local:
                    continue
                self.assertEqual(self.found('%s (%s)' % (local, word), lang, names), [], lang)
                if {**names.alone, **names}.get(word, word) != word:
                    self.assertEqual(self.found(word, lang, names), [word], lang)
                    self.assertEqual(self.found('Qz (%s)' % word, lang, names), [word], lang)
                    judged.add(lang)
        self.assertLessEqual({'de', 'ja', 'th'}, judged)
        self.assertFalse(set(gamedata.class_codes(self.cat).values()) & set(lp.game_names(self.cat, 'ru', self.geos).alone))

    def test_unique_without_a_word_of_the_client(self):
        """Уникальный предмет, которого клиент языка не перевёл (у тайского — ни одного), верно назван по-английски, хоть так же зовут и узел, а у узла
        перевод есть. Где имя у предмета есть, английское — не на том языке."""
        name = 'The Unborn Lich'
        for lang in ('ru', 'de', 'ja', 'ko', 'th'):
            layer = self.cat['lang'][lang]
            rest = {loc: en for loc, en in (layer.get('uniques') or {}).items() if name not in (en if isinstance(en, list) else [en])}
            bare = dict(self.cat, lang=dict(self.cat['lang'], **{lang: dict(layer, uniques=rest)}))
            self.assertEqual(self.found(name, lang, lp.game_names(bare, lang, self.geos)), [], lang)
            self.assertEqual(self.found(name, lang, lp.game_names(self.cat, lang, self.geos)), [name] if len(rest) < len(layer.get('uniques') or {}) else [], lang)

    def test_boss_without_a_word_of_the_client(self):
        """Босса, которого клиент хоть в одной записи не перевёл, программа верно зовёт по-английски. Переведён везде — английское имя не на том
        языке."""
        fights, kept = bossdanger.load(self.cat), {}
        for lang in ('ru', 'de', 'fr', 'tr', 'ja'):
            names, called = lp.game_names(self.cat, lang, self.geos), {}
            for b in fights.bosses.values():
                called.setdefault(b['name'][fights.lang('en')], set()).add(b['name'][fights.lang(lang)])
            for en, local in called.items():
                self.assertEqual([self.found(x, lang, names) for x in local], [[]] * len(local), (lang, en))
                self.assertEqual(self.found(en, lang, names), [] if en in local else [en.strip()], lang)
            kept[lang] = {en for en, local in called.items() if en in local}
        self.assertTrue(kept['fr'] and kept['tr'], kept)

    def test_phrases_nobody_saw(self):
        """Фраза встречена, когда её куски стоят в одной строке по порядку и целыми словами, а у слова с формами — когда встретилась любая. Фраза,
        где своих слов нет, в счёт не идёт."""
        texts = {'этап «%s»: статы — %d': 'x', 'шаг|шага|шагов': 'x', '{1} {0}': 'x', 'есть##ответ': 'Il\xa0y a', 'уйдёт: %s': 'x', 'до %d': '%dまで'}
        with mock.patch.object(i18n, 'table', lambda lang: {'texts': texts}):
            unread, other, third = lp.Unread('ru'), lp.Unread('ja'), lp.Unread('fr')
        self.assertEqual((unread.total, sorted(unread.left)), (5, sorted(x for x in texts if x != '{1} {0}')))
        for lines, left in ((['этап «Zz', 'Zz»: статы — 5'], 5), (['статы — 5 · этап «Zz»:'], 5), (['было', 'этап «Zz»: статы\xa0— 5 · ещё'], 4),
                            (['шагомер', 'пошаговый'], 4), (['14 шагов'], 3), ([], 3), (['Есть', 'весть', 'есть-то'], 2), (['дом 5', 'медь 5'], 2),
                            (['до\xa05'], 1), (['уйдёт:\xa0Zz'], 0)):
            unread.meet(lines)
            self.assertEqual(len(unread.left), left, lines)
        self.assertEqual(unread.total, 5)
        other.meet(['ステップ5まで進む'])            # в письме без пробелов слово стоит вплотную к другим
        self.assertNotIn('до %d', other.left)
        third.meet(['Il y a'])                      # неразрывный пробел бывает и в самом переводе
        self.assertNotIn('есть##ответ', third.left)

    def test_piece_of_a_long_line(self):
        """Замечания стоят в одной строке: в отчёт идёт кусок, где слово видно."""
        long = 'а' * 400 + ' Zz ' + 'б' * 400
        for line in ('Zz', 'Zz ' + long, long, long + ' Zz', 'а' * 157 + 'Zz', 'а' * 159 + 'Zz'):
            got = lp.piece(line, 'Zz')
            self.assertIn('Zz', got)
            self.assertIn(got, line)
            self.assertLessEqual(len(got), 160)

    def test_failure_the_check_made_itself(self):
        """Строка журнала о сбое, который устроила сама проверка, — не сбой программы; такая же о другом плане — сбой."""
        mine, other = ("plan %s: the previous version was not put back (PermissionError(13, 'Zz'))" % x for x in ('zz', 'qz'))
        own = mine.partition(' (')[0]
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / 'server.log'
            for text, meant, bad in ((mine, (own,), False), (mine, (), True), (other, (own,), True), (mine + '\n' + other, (own,), True), ('', (), False)):
                log.write_text('2026-12-25 05:00:00 start\n%s\n' % text, encoding='utf-8')
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(bool(hp.failures(Path(tmp), meant)), bad, (text, meant))


class PageTest(unittest.TestCase):
    """Проверка от начала до конца на маленьком плане: что автор видит на странице, когда ошибся."""
    setUpClass = classmethod(pages.RunTest.setUpClass.__func__)
    run_check = pages.RunTest.run_check

    def check(self, *views, langs='ru'):
        return self.run_check(lp, views, '--data-root', str(ROOT), '--client', 'en', '--langs', langs, '--upto', 'clearfell')

    SHUT = """(() => {
      const ask = window.fetch, met = new Set();
      window.fetch = (url, how) => {
        const mine = /^.api.(build|plans)$/.test(String(url).split('?')[0]) && how && how.body;
        if (!mine || met.has(mine)) return ask.call(window, url, how);
        met.add(mine);
        return Promise.reject(new TypeError('Failed to fetch'));
      };
    })();
    """

    def test_mistakes_are_named_on_the_page(self):
        first = 'нужен хотя бы один этап — тот, что действует с самого начала'
        busy = 'нет доступа к «%s» — занято другой программой или не хватает прав'
        views = {'refuse': (first, 'нет ни одной версии дерева', 'план не записан: %s', busy),
                 'files': ('план не добавлен: %s', 'ошибка в строке {0}, знак {1}', 'слишком длинное число', busy),
                 'wreck:play': ('%s: вариант не выбран',), 'wreck#build': ('Умение даёт только предмет — по плану такой предмет назван неточно',),
                 'ov=answer:forge': ('база для рунной ковки##окно',), 'ov=answer:flag': ('нет → есть',)}
        langs = ('ru', 'ja')
        code, got, said = self.check(*views, langs=','.join(langs))
        self.assertNotEqual(code, 2, said)
        scenes = [[v[0] for v in scene if v[0] in views] for _, scene in lp.SCENES]         # виды сцены идут на одном языке за другим
        order = [(lang, view) for scene in scenes for lang in langs for view in scene]
        for (lang, view), res in zip(order, got, strict=True):
            unread, lines = lp.Unread(lang), [x for _, x, *_ in lp.chunks(res)]
            unread.meet(lines)
            self.assertEqual([x for x in views[view] if x in unread.left], [], (lang, view))
            if view == 'refuse':            # отказы стоят списком: у каждого своя строка — и там, где между словами нет пробелов
                self.assertIn(i18n.to(i18n.tr(first), lang), lines, lang)

    def test_right_instead_of_wrong(self):
        """Правка и файл, которые программа примет: отказа нет, и это видно, хоть диск правку и не пишет («план не записан» — отказ не о ней).
        Каждую из них Windows с первого раза не пустила (net::ERR_NO_BUFFER_SPACE): проверка послала ещё раз."""
        right = json.dumps(hostile.bundle(*hostile.base(), title='Qz', uid='0f1e2d3c4b5a'))
        with mock.patch.object(hostile, 'wrong_edits', lambda *a: {'save': [('', {'title': 'Zz'})], 'check': []}), \
                mock.patch.object(hostile, 'wrong_files', lambda: [right]), mock.patch.object(hp, 'WATCH', self.SHUT + hp.WATCH):
            code, got, said = self.check('refuse', 'files')
        self.assertEqual((code, [x['ready'] for x in got]), (2, [False, False]), said)
        self.assertIn('правка 1 — отказ не о том: ', got[0]['late'])
        self.assertIn('файл 1 — отказа нет', got[1]['late'])


if __name__ == '__main__':
    unittest.main()
