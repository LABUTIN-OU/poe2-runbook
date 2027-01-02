# -*- coding: utf-8 -*-
"""Журнал ответов F2 (f2log.py): каждая скопированная вещь с её словом — в файл, раз на ответ, и по записи ответ повторяется."""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import f2log  # noqa: E402
import itemcopy  # noqa: E402
from test_craftdesk import NewDeskCase, item_text, mod_text  # noqa: E402


def rows(folder, name=f2log.NAME):
    return [json.loads(x) for x in (Path(folder) / name).read_text(encoding='utf-8').splitlines()]


class JournalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = f2log.Journal(self.tmp.name)
        self.addCleanup(self.log.close)
        self.run = types.SimpleNamespace(id='r1', worn={'helmet/': {'at': 1.0, 'item': {'name': 'Шлем'}}})

    def note(self, at, kind='sell', text='Предмет'):
        return self.log.note(self.run, {'at': at}, text, {'answer': {'kind': kind}, 'rows': []}, '1.0.1.31')

    def test_one_line_per_answer_and_the_gear_only_when_it_changes(self):
        """Тот же ответ о той же копии второй раз не пишется, другой ответ о ней и та же вещь, скопированная снова, — пишутся; надетое —
        перед первым ответом и когда оно переменилось."""
        self.assertEqual([self.note(5.0), self.note(5.0), self.note(5.0, 'keep'), self.note(6.0, 'keep')], [True, False, True, True])
        self.run.worn['belt/'] = {'at': 7.0, 'item': {'name': 'Пояс'}}
        self.note(8.0)
        self.log.close()
        got = rows(self.tmp.name)
        self.assertEqual([sorted(x['worn']) if 'worn' in x else (x['at'], x['answer']['kind']) for x in got],
                         [['helmet/'], (5.0, 'sell'), (5.0, 'keep'), (6.0, 'keep'), ['belt/', 'helmet/'], (8.0, 'sell')])
        self.assertEqual((got[1]['text'], got[1]['v'], got[1]['run']), ('Предмет', '1.0.1.31', 'r1'))

    def test_a_long_journal_starts_anew_and_keeps_the_previous_one(self):
        with mock.patch.object(f2log, 'LIMIT', 200):
            for n in range(12):
                self.note(float(n), text='x' * 60)
            self.log.close()
        old, new = rows(self.tmp.name, f2log.OLD), rows(self.tmp.name)
        self.assertEqual(new[-1]['at'], 11.0)
        self.assertLess(old[-1]['at'], new[0]['at'])
        self.assertEqual(sorted(p.name for p in Path(self.tmp.name).iterdir()), sorted([f2log.NAME, f2log.OLD]))

    def test_no_disk_no_trouble(self):
        """Файл не пишется (на его месте папка) — программа об этом не падает и не ждёт."""
        (Path(self.tmp.name) / f2log.NAME).mkdir()
        self.assertTrue(self.note(1.0))
        self.log.close()
        self.assertEqual([p.name for p in Path(self.tmp.name).iterdir()], [f2log.NAME])


class WindowTest(NewDeskCase):
    def settled(self):
        """Состояние страницы, когда счёт пути, который заказало окно, закончен."""
        app = self.app
        for _ in range(60):
            v = app.view()
            if not app._path_jobs:
                return v
            app._path_run(app._path_jobs.pop(min(app._path_jobs, key=lambda k: app._path_rank(app._path_jobs[k]))))
        self.fail('счёт пути не кончается')

    def test_the_window_writes_what_it_said(self):
        """Скопирована вещь — в журнале её текст, каким его дала игра, и то же слово, что у окна; из текста выходит та же вещь. Ответа ещё нет
        («СЧИТАЮ») — не пишется ничего. Без журнала (сервер из исходников, проверки) не пишется никуда."""
        folder = Path(self.tmp.name) / 'data'
        folder.mkdir()
        text = item_text('Шлемы', 'Редкий', 'Проба пера', 'Тиара волшебника', props=['Энергетический щит: 86'], ilvl=70,
                         mods=[mod_text(self.cat, 'IncreasedLife5'), mod_text(self.cat, 'ColdResist4', 23)])
        self.assertTrue(self.app.take_copy(text, ts=200.0))
        self.settled()
        self.assertEqual(list(folder.iterdir()), [])
        self.app.f2 = f2log.Journal(folder)
        self.addCleanup(self.app.f2.close)
        self.assertTrue(self.app.take_copy(text, ts=300.0))
        first = self.app.view()['copy']
        cp = self.settled()['copy']
        self.app.view()
        self.app.f2.close()
        worn, *said = rows(folder)
        self.assertEqual(sorted(worn['worn']), sorted(self.app.run.worn))
        self.assertEqual(len(said), 1, 'ответ «СЧИТАЮ» записан' if first.get('pending') else said)
        self.assertEqual((said[0]['answer']['kind'], [(r['row'], r['key']) for r in said[0]['rows']]),
                         (cp['answer']['kind'], [(r['row'], r['key']) for r in cp['rows']]))
        self.assertEqual([set(r['hero']) <= {'hero_survival', 'hero_damage'} for r in said[0]['rows']], [True] * len(cp['rows']))
        self.assertTrue(itemcopy.same_item(itemcopy.parse(said[0]['text']), itemcopy.parse(text)))

    def test_an_answer_that_failed_is_written_too(self):
        folder = Path(self.tmp.name) / 'data'
        folder.mkdir()
        self.app.f2 = f2log.Journal(folder)
        self.addCleanup(self.app.f2.close)
        self.assertTrue(self.app.take_copy(item_text('Шлемы', 'Обычный', 'Тиара волшебника', props=['Энергетический щит: 86']), ts=300.0))
        with mock.patch.object(itemcopy, 'compare', side_effect=RuntimeError('проба')):
            self.assertIn('не посчитано', str(self.app.view()['copy']['note']))
        self.app.f2.close()
        self.assertEqual([(x['answer'], x['rows']) for x in rows(folder) if 'text' in x], [(None, [])])


if __name__ == '__main__':
    unittest.main()
