# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Сказанное игроком не теряется: файл занят другой программой, испорчен, не записывается (keepfile.py). План, файл которого занят, — тоже.

Запуск: python -m unittest planner.test_keepfile
"""
import _winapi
import contextlib
import io
import json
import os
import random
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import appsettings  # noqa: E402
import core  # noqa: E402
import desktop  # noqa: E402
import keepfile  # noqa: E402
import planlib  # noqa: E402
import server  # noqa: E402
from test_planlib import CHAR_SCREEN, Lib, area, ln  # noqa: E402
from test_refusals import READ, held  # noqa: E402

A, B = '20261111-200703', '20261111-210000'
WAND = {'at': 5.0, 'item': {'mods': [], 'name': 'Жезл', 'rarity': 'rare'}}


def at(path, ts):
    os.utime(path, (ts, ts))


def zeros(path):
    """Файл после отключения питания: имя и размер на месте, а слов нет."""
    path.write_bytes(b'\0' * path.stat().st_size)


def cut(path):
    path.write_bytes(path.read_bytes()[:path.stat().st_size // 2])


def words(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


class Killed(BaseException):
    """Программу сняли посреди записи: дальше в ней не выполняется ничего."""


@unittest.skipUnless(os.name == 'nt', 'занятые файлы Windows')
class KeptTest(Lib):
    """Один файл: {'marks': [...], 'worn': {...}} и лог, который программа соберёт и сама."""

    def setUp(self):
        super().setUp()
        self.path = self.root / 'runs' / 'hero.json'
        self.copy, self.wait = keepfile.beside(self.path, keepfile.COPY), keepfile.beside(self.path, keepfile.WAIT)

    def open(self):
        """Программа поднялась и читает файл. -> (файл, слова в её памяти)."""
        memory = {}

        def take(saved):
            memory.clear()
            memory.update(marks=list(saved.get('marks') or []), worn=dict(saved.get('worn') or {}))
        kept = keepfile.Kept(self.path, dict, take, lambda: memory, more=lambda: {'events': [1, 2, 3]})
        kept.load()
        return kept, memory

    def first(self):
        """Файл, в котором уже есть отметка и надетое."""
        kept, memory = self.open()
        memory['marks'].append('a')
        memory['worn']['weapon'] = 'Жезл'
        self.assertTrue(kept.save())
        self.assertEqual(words(self.path), {'marks': ['a'], 'worn': {'weapon': 'Жезл'}, 'events': [1, 2, 3]})
        self.assertEqual(words(self.copy), {'marks': ['a'], 'worn': {'weapon': 'Жезл'}})
        return kept, memory

    def beside(self):
        return sorted(p.name for p in self.path.parent.iterdir())

    def test_a_busy_file_waits_and_the_mark_joins_it(self):
        """Файл занят, копии нет: отметка ложится рядом, файл цел, а потом в нём есть и прежнее, и новое."""
        self.first()
        self.copy.unlink()
        was, lock = self.path.read_bytes(), threading.RLock()
        with held(self.path):
            kept, memory = self.open()
            self.assertEqual((memory, kept.blind), ({'marks': [], 'worn': {}}, True))
            memory['marks'].append('b')
            self.assertTrue(kept.save())
            self.assertFalse(kept.again(lock))
        self.assertEqual(self.path.read_bytes(), was)
        self.assertTrue(kept.again(lock))
        self.assertEqual(memory, {'marks': ['a', 'b'], 'worn': {'weapon': 'Жезл'}})
        self.assertEqual(words(self.path), {**memory, 'events': [1, 2, 3]})
        self.assertEqual((kept.blind, kept.lost, self.beside()), (False, None, ['hero.json', 'hero.json.copy']))
        self.assertFalse(kept.again(lock))

    def test_a_released_file_is_read_before_it_is_written(self):
        """Файл уже отпустили, а программа его ещё не перечитала: запись его не трогает — иначе прежние слова стёрлись бы сейчас."""
        self.first()
        self.copy.unlink()
        was = self.path.read_bytes()
        with held(self.path):
            kept, memory = self.open()
        memory['marks'].append('b')
        self.assertTrue(kept.save())
        self.assertEqual((self.path.read_bytes(), words(self.wait)['now']['marks']), (was, ['b']))
        kept.again(threading.RLock())
        self.assertEqual(words(self.path)['marks'], ['a', 'b'])

    def test_a_busy_file_is_known_by_its_copy(self):
        """Копия есть: игрок видит свои отметки сразу. Снятое им, пока файл занят, снимается и в файле."""
        self.first()
        with held(self.path):
            kept, memory = self.open()
            self.assertEqual((memory, kept.blind), ({'marks': ['a'], 'worn': {'weapon': 'Жезл'}}, False))
            del memory['worn']['weapon']
            memory['marks'].append('b')
            self.assertTrue(kept.save())
        kept.again(threading.RLock())
        self.assertEqual(words(self.path), {'marks': ['a', 'b'], 'worn': {}, 'events': [1, 2, 3]})

    def test_the_program_closed_before_the_file_was_released(self):
        """Файл занят, и программу закрыли: сказанное ждёт рядом с ним до следующего запуска — и до того, как файл отпустят."""
        self.first()
        self.copy.unlink()
        with held(self.path):
            kept, memory = self.open()
            memory['marks'].append('b')
            kept.save()
            again, memory = self.open()
            self.assertEqual((memory['marks'], again.blind), (['b'], False))
            memory['marks'].append('c')
            again.save()
        for _ in range(2):      # запуск, при котором файл свободен, и следующий
            _, memory = self.open()
            self.assertEqual(memory, {'marks': ['a', 'b', 'c'], 'worn': {'weapon': 'Жезл'}})
            self.assertEqual(self.beside(), ['hero.json', 'hero.json.copy'])

    def test_the_news_beside_is_held_too(self):
        """Программу запустили заново, пока держат отложенное, — одно или вместе с файлом: чего она не прочла, того не стирает, не удаляет и
        не считает прочитанным. Новое ложится в следующее."""
        for share in (0, READ):
            for names in (['wait'], ['path', 'wait']):
                with self.subTest(share=share, held=names):
                    kept, memory = self.first()
                    with held(self.path, share=READ):
                        memory['marks'].append('b')
                        self.assertTrue(kept.save())
                        was = self.wait.read_bytes()
                    with held(*(getattr(self, n) for n in names), share=share):
                        kept, memory = self.open()
                        self.assertEqual(memory['marks'], ['a', 'b'] if share else ['a'])       # с READ оно читается — но не заменяется и не удаляется
                        self.assertEqual((kept.busy is None, kept.blind), (bool(share), False))
                        memory['marks'].append('c')
                        for _ in range(2):
                            self.assertTrue(kept.save())
                            kept._next = 0
                            self.assertFalse(kept.again(threading.RLock()))
                        self.assertEqual(words(self.wait.with_name('hero.json.wait-2'))['now']['marks'], [*memory['marks']])
                    self.assertEqual(self.wait.read_bytes(), was)
                    kept._next = 0
                    kept.again(threading.RLock())
                    kept.save()
                    self.assertEqual((memory, words(self.path)['marks']), ({'marks': ['a', 'b', 'c'], 'worn': {'weapon': 'Жезл'}}, ['a', 'b', 'c']))
                    self.assertEqual(self.beside(), ['hero.json', 'hero.json.copy'])
                    self.assertEqual(self.open()[1], memory)
                    for p in self.path.parent.iterdir():
                        p.unlink()

    def test_the_last_word_is_the_last(self):
        """Отложенное не прочесть, и о слове в нём программа не знает. Игрок сказал другое, потом вернул то, что видел: его последнее слово — оно, а
        не то, что ждало рядом. Снятое тоже."""
        for says, want in ((['Лук', 'Жезл'], 'Жезл'), (['Лук'], 'Лук'), ([None, 'Жезл'], 'Жезл'), ([None], None), ([], 'Посох')):
            with self.subTest(says=says):
                kept, memory = self.first()
                with held(self.path, share=READ):
                    memory['worn']['weapon'] = 'Посох'
                    self.assertTrue(kept.save())
                with held(self.path, self.wait):
                    kept, memory = self.open()
                    self.assertEqual(memory['worn'], {'weapon': 'Жезл'})
                    for word in says:
                        memory['worn'].update(weapon=word)
                        if word is None:
                            del memory['worn']['weapon']
                        self.assertTrue(kept.save())
                kept.again(threading.RLock())
                self.assertEqual((memory['worn'].get('weapon'), words(self.path)['worn'].get('weapon')), (want, want))
                for p in self.path.parent.iterdir():
                    p.unlink()

    def test_a_word_taken_back_while_there_was_nowhere_to_write(self):
        """Файл и копия заняты, а места на диске нет: игрок надел и снял. Что надето в файле, программа ещё не видела, — а последнее слово всё равно за
        игроком: и когда место так и не появилось, и когда новое успело лечь рядом (part — рядом уже лежало прежнее)."""
        for room, part in ((False, False), (True, False), (True, True), (False, True)):
            with self.subTest(room=room, part=part):
                self.first()
                with held(self.path, self.copy):
                    kept, memory = self.open()
                    self.assertEqual((memory['worn'], kept.blind), ({}, True))
                    if part:
                        memory['marks'].append('b')
                        self.assertTrue(kept.save())
                    with mock.patch.object(keepfile, 'put', side_effect=OSError(28, 'No space left on device')):
                        for worn in ({'weapon': 'Посох'}, {}):
                            memory['worn'].clear()
                            memory['worn'].update(worn)
                            self.assertFalse(kept.save())
                            self.assertEqual(kept.failed.errno, 28)
                    if room:
                        self.assertTrue(kept.save())
                        self.assertIsNone(kept.failed)
                        with mock.patch.object(keepfile, 'put', side_effect=AssertionError):
                            self.assertTrue(kept.save())        # всё уже рядом: то же самое ещё раз не пишется
                        kept, memory = self.open()
                self.assertTrue(kept.again(threading.RLock()))
                want = {'marks': ['a', 'b'] if part else ['a'], 'worn': {}}
                self.assertEqual((memory, words(self.path)), (want, {**want, 'events': [1, 2, 3]}))
                with held(self.path, share=READ):
                    self.assertTrue(kept.save())            # всё уже в файле: рядом ничего не ложится
                self.assertEqual((self.beside(), kept.failed), (['hero.json', 'hero.json.copy'], None))
                for p in self.path.parent.iterdir():
                    p.unlink()

    def test_the_words_pass_to_another_object(self):
        """Лог перечитан, и героя программа собрала заново: файл ведёт новый объект. Всё на диске — он читает файл. Файл занят, сказанное лежит рядом или не
        записано никуда — ничего не пропало: слова перешли из памяти прежнего."""
        def another(kept):
            return self.rebuilt(kept)['marks']
        full = mock.patch.object(keepfile, 'put', side_effect=OSError(28, 'No space left on device'))
        kept, memory = self.first()
        self.path.write_text(json.dumps({'marks': ['a', 'x']}), encoding='utf-8')
        self.assertEqual(another(kept), ['a', 'x'])
        with held(self.path):
            self.assertEqual((another(kept), type(kept.busy)), (['a', 'x'], PermissionError))
            self.say(kept, 'b')
            self.assertEqual(another(kept), ['a', 'x', 'b'])
        kept.again(threading.RLock())
        with held(self.path, share=READ), full:
            self.say(kept, 'c', False)
            self.assertEqual(another(kept), ['a', 'x', 'b', 'c'])
        self.assertTrue(kept.save())
        self.assertEqual((another(kept), words(self.path)['marks'], self.beside()), ([*'axbc'], [*'axbc'], ['hero.json', 'hero.json.copy']))

    def say(self, kept, word, done=True):
        saved = kept.give()
        saved['marks'].append(word)
        self.assertEqual(kept.save(), done)

    def rebuilt(self, kept):
        """Слова теперь держит новый объект. -> его память."""
        memory = {}

        def take(saved):
            memory.clear()
            memory.update(marks=list(saved.get('marks') or []), worn=dict(saved.get('worn') or {}))
        kept.hand(take, lambda: memory, kept.more)
        return memory

    def clean(self):
        for p in self.path.parent.iterdir():
            p.unlink()

    def test_an_emptied_memory_is_not_the_players_word(self):
        """Новый объект берёт слова такими, какими они записаны, в файл или рядом: память прежнего могли уже очистить."""
        for busy in (False, True):
            with self.subTest(busy=busy):
                kept, memory = self.first()
                with held(self.path, share=READ) if busy else contextlib.nullcontext():
                    self.say(kept, 'b')
                    memory['marks'].clear()
                    memory['worn'].clear()
                    self.assertEqual(self.rebuilt(kept), {'marks': ['a', 'b'], 'worn': {'weapon': 'Жезл'}})
                self.clean()

    def test_memory_is_newer_than_the_copy(self):
        """Копию держат, и последних слов в ней нет, а файл при работающей программе стёрли или испортили. Прочитанное и сказанное у неё в памяти: с тем она
        и остаётся, и файл пишется заново. О потере не говорится — её нет."""
        for harm in (Path.unlink, zeros, cut):
            with self.subTest(harm.__name__):
                kept, memory = self.first()
                with held(self.copy):
                    self.say(kept, 'b')
                    harm(self.path)
                    memory = self.rebuilt(kept)
                    self.assertEqual((memory, kept.lost), ({'marks': ['a', 'b'], 'worn': {'weapon': 'Жезл'}}, None))
                    self.assertEqual(words(self.path), {**memory, 'events': [1, 2, 3]})
                self.assertEqual(words(self.copy)['marks'], ['a'])
                harm(self.path)
                memory['marks'].remove('a')
                kept.load()                                     # и того, что ещё не записано, чтение не теряет
                self.assertEqual((memory['marks'], words(self.path)['marks'], words(self.copy)['marks'], kept.lost), (['b'], ['b'], ['b'], None))
                self.clean()

    def test_the_next_start_reads_what_the_copy_does_not_have(self):
        """Файла нет, копия старше, а новый файл не записать: рядом ложится всё, чем память отличается от копии, — следующий запуск знает то же."""
        real = keepfile.put

        def put(path, *a, **k):
            if Path(path) == self.path:
                raise OSError(28, 'No space left on device')
            return real(path, *a, **k)
        for copy in (True, False):
            with self.subTest(copy=copy):
                kept, memory = self.first()
                with held(self.copy):
                    self.say(kept, 'b')
                    memory['worn'].clear()
                    self.assertTrue(kept.save())
                self.path.unlink()
                if not copy:
                    self.copy.unlink()
                with mock.patch.object(keepfile, 'put', put):
                    memory = self.rebuilt(kept)
                    self.assertEqual((memory, kept.stuck.errno, kept.failed), ({'marks': ['a', 'b'], 'worn': {}}, 28, None))
                    self.assertEqual(self.open()[1], memory)
                self.assertEqual(self.open()[1], memory)
                self.assertEqual((words(self.path), self.beside()), ({**memory, 'events': [1, 2, 3]}, ['hero.json', 'hero.json.copy']))
                self.clean()

    def test_the_folder_was_not_there(self):
        """Папки с данными не видно, как у сетевого диска без сети, — а потом она есть. Файл не прочитан, и поверх него ничего не пишется."""
        disk, away, lock = self.root / 'disk', self.root / 'away', threading.RLock()
        self.path = self.root / 'net' / 'hero.json'
        self.copy, self.wait = keepfile.beside(self.path, keepfile.COPY), keepfile.beside(self.path, keepfile.WAIT)
        disk.mkdir()
        _winapi.CreateJunction(str(disk), str(self.path.parent))
        nothing = {'marks': [], 'worn': {}}

        def start():
            self.first()
            os.rename(disk, away)
            kept, memory = self.open()
            self.assertEqual((memory, kept.busy, kept.lost), (nothing, None, None))
            return kept, memory

        def back(kept, memory, marks, worn):
            self.assertEqual((memory, kept.busy, kept.stuck, kept.failed), ({'marks': marks, 'worn': worn}, None, None, None))
            self.assertEqual((words(self.path), self.beside()), ({**memory, 'events': [1, 2, 3]}, ['hero.json', 'hero.json.copy']))
            self.assertFalse(kept.again(lock))
            self.clean()
        kept, memory = start()                                      # пока её не было, ничего не сказано: слова показаны, как только она есть
        self.assertFalse(kept.again(lock))
        os.rename(away, disk)
        self.assertTrue(kept.again(lock))
        back(kept, memory, ['a'], {'weapon': 'Жезл'})
        kept, memory = start()                                      # сказано, когда она уже есть, а программа об этом ещё не знает
        os.rename(away, disk)
        was = self.path.read_bytes()
        self.say(kept, 'b')
        self.assertEqual((self.path.read_bytes(), words(self.wait)['now']['marks'], type(kept.busy)), (was, ['b'], FileExistsError))
        self.assertTrue(kept.again(lock))
        back(kept, memory, ['a', 'b'], {'weapon': 'Жезл'})
        kept, memory = start()                                      # сказано без неё: надето и снято — последнее слово за игроком
        for worn in ({'weapon': 'Посох'}, {}):
            memory['worn'].clear()
            memory['worn'].update(worn)
            self.assertFalse(kept.save())
        self.say(kept, 'b', False)
        self.assertEqual(self.rebuilt(kept), {'marks': ['b'], 'worn': {}})
        memory = kept.give()
        os.rename(away, disk)
        self.assertTrue(kept.again(lock))
        back(kept, memory, ['a', 'b'], {})
        kept, memory = start()                                      # сказано то же, что в файле и было: писать нечего, и беды больше нет
        memory['worn']['weapon'] = 'Жезл'
        self.assertFalse(kept.save())
        os.rename(away, disk)
        self.assertTrue(kept.again(lock))
        back(kept, memory, ['a'], {'weapon': 'Жезл'})
        for said in ('b', None):                                    # самого файла нет, есть копия
            self.first()
            self.path.unlink()
            os.rename(disk, away)
            kept, memory = self.open()
            os.rename(away, disk)
            if said:
                self.say(kept, said)
            self.assertTrue(kept.again(lock))
            back(kept, memory, ['a', said] if said else ['a'], {'weapon': 'Жезл'})
        kept, memory = self.first()                                 # самого файла нет, есть отложенное прежним запуском
        with held(self.path):
            self.say(self.open()[0], 'b')
        self.path.unlink()
        self.copy.unlink()
        os.rename(disk, away)
        kept, memory = self.open()
        os.rename(away, disk)
        self.say(kept, 'c')
        self.assertTrue(kept.again(lock))
        back(kept, memory, ['a', 'b', 'c'], {'weapon': 'Жезл'})

    def test_the_folder_goes_away_while_the_program_works(self):
        """Папка пропала при работающей программе и вернулась — с тем файлом, который программа читала: всё, что игрок с тех пор снял, снято и в нём."""
        disk, away = self.path.parent, self.path.parent.with_name('away')
        disk.mkdir(exist_ok=True)
        full = mock.patch.object(keepfile, 'put', side_effect=FileNotFoundError(3, 'no such folder'))
        for again in (False, True):
            with self.subTest(again=again):
                kept, memory = self.first()
                self.say(kept, 'b')
                os.rename(disk, away)
                with full:
                    memory = self.rebuilt(kept)                     # лог перечитан, а файла нет
                    memory['marks'].remove('a')
                    self.assertFalse(kept.save())
                    memory = self.rebuilt(kept)
                    self.say(kept, 'c', False)
                    self.assertEqual((memory['marks'], kept.lost), (['b', 'c'], None))
                os.rename(away, disk)
                kept.again(threading.RLock()) if again else kept.save()
                kept.again(threading.RLock())
                self.assertEqual((memory['marks'], words(self.path)['marks'], self.beside()), (['b', 'c'], ['b', 'c'], ['hero.json', 'hero.json.copy']))
                self.clean()

    def test_the_news_beside_vanishes_while_the_program_works(self):
        """Файл занят, новое лежит рядом, и это новое стёрли или испортили при работающей программе: она его помнит."""
        for harm in (Path.unlink, zeros):
            with self.subTest(harm.__name__):
                kept, memory = self.first()
                with held(self.path, share=READ):
                    self.say(kept, 'b')
                    harm(self.wait)
                    kept.load()
                    self.assertEqual((memory['marks'], kept.lost), (['a', 'b'], None))
                self.assertTrue(kept.save())
                self.assertEqual((words(self.path)['marks'], self.open()[1]['marks']), (['a', 'b'], ['a', 'b']))
                self.clean()

    def test_many_words_lie_in_one_file(self):
        """Файл занят долго: рядом лежит одно отложенное, а не по одному на каждое слово."""
        kept, memory = self.first()
        with held(self.path):
            for word in 'bcde':
                memory['marks'].append(word)
                self.assertTrue(kept.save())
            self.assertEqual(self.beside(), ['hero.json', 'hero.json.copy', 'hero.json.wait'])
            self.assertEqual(self.open()[1]['marks'], [*'abcde'])
        self.assertEqual(self.open()[1]['marks'], [*'abcde'])

    def test_the_news_that_is_already_in_the_file(self):
        """Файл записан, а отложенное удалить не дают: оно старше того, что в файле, и при следующем запуске поверх нового не ляжет."""
        kept, memory = self.first()
        with held(self.path, share=READ):
            memory['worn']['weapon'] = 'Посох'
            memory['marks'].append('b')
            self.assertTrue(kept.save())
        with held(self.wait, share=READ):
            for word in ('Лук', 'Жезл', 'Копьё'):
                memory['worn']['weapon'] = word
                memory['marks'][:] = ['a', word]
                self.assertTrue(kept.save())
                self.assertEqual((words(self.path)['worn'], kept.stuck), ({'weapon': word}, None))       # файл свободен — он и пишется
                again, seen = self.open()
                self.assertEqual((seen, words(self.path)['worn']), (memory, {'weapon': word}))
        self.assertEqual(self.open()[1], memory)
        self.assertEqual(self.beside(), ['hero.json', 'hero.json.copy'])

    def test_broken_news(self):
        """Отложенное испорчено: оно отставляется, как и сам файл, о пропавшем говорится — с того времени, когда файл писался; отложенное после
        него — цело."""
        kept, memory = self.first()
        with held(self.path, share=READ):
            memory['marks'].append('b')
            self.assertTrue(kept.save())
            with held(self.wait, share=READ):
                memory['marks'].append('c')
                self.assertTrue(kept.save())
        zeros(self.wait)
        bad = self.wait.read_bytes()
        at(self.path, 1000.0)
        kept, memory = self.open()
        self.assertEqual((memory['marks'], kept.lost, words(self.path)['marks']), (['a', 'c'], 1000.0, ['a', 'c']))
        self.assertEqual([p.read_bytes() for p in self.path.parent.iterdir() if keepfile.BAD in p.name], [bad])
        self.assertEqual(len(self.beside()), 3)

    def test_broken_news_is_told_once(self):
        """Отложенное испорчено, а файл ещё занят: о пропаже сказано сразу — и один раз, хотя убрать испорченное не дают."""
        self.first()
        with held(self.path):
            self.say(self.open()[0], 'b')
            zeros(self.wait)
            kept, memory = self.open()
            self.assertIsNotNone(kept.lost)
            kept.lost = None
            with held(self.wait, share=READ):
                for _ in range(2):
                    kept.load()
                    kept.again(threading.RLock())
        with held(self.wait, share=READ):
            kept.again(threading.RLock())
            kept.load()
            self.assertEqual((memory['marks'], kept.busy, kept.lost), (['a'], None, None))
        self.assertTrue(kept.save())
        self.assertEqual((words(self.path)['marks'], [n for n in self.beside() if '.wait' in n and '.bad' not in n]), (['a'], []))

    def test_the_copy_is_held(self):
        """Файл испорчен или пропал, а копию держит другая программа: слова есть, их только не прочесть, — программа ждёт, а не начинает с пустого."""
        for spoil in (zeros, lambda p: p.unlink()):
            with self.subTest(spoil=spoil):
                self.first()
                spoil(self.path)
                was = self.path.read_bytes() if self.path.exists() else None
                with held(self.copy):
                    kept, memory = self.open()
                    self.assertEqual((memory['marks'], kept.blind, kept.lost), ([], True, None))
                    memory['marks'].append('b')
                    self.assertTrue(kept.save())
                    self.assertFalse(kept.again(threading.RLock()))
                    self.assertEqual(self.path.read_bytes() if self.path.exists() else None, was)
                self.assertTrue(kept.again(threading.RLock()))
                self.assertEqual((memory, words(self.path)['marks'], kept.lost), ({'marks': ['a', 'b'], 'worn': {'weapon': 'Жезл'}}, ['a', 'b'], None))
                for p in self.path.parent.iterdir():
                    p.unlink()

    def test_who_waited_for_the_file_is_told(self):
        """Файл испорчен и занят, копии нет: что в нём было, неизвестно. Отпустили — программа это узнала, и кто ждал (late), зовётся один раз, даже
        когда прежних слов не нашлось и нового нет."""
        self.first()
        self.copy.unlink()
        zeros(self.path)
        calls = []
        with held(self.path, share=READ):
            kept, memory = self.open()
            kept.late = lambda: calls.append(1)
            memory['marks'].append('b')
            self.assertTrue(kept.save())
            for _ in range(2):
                self.assertFalse(kept.again(threading.RLock()))
            self.assertEqual((kept.blind, calls), (True, []))
        self.assertTrue(kept.again(threading.RLock()))
        self.assertFalse(kept.again(threading.RLock()))
        self.assertEqual((kept.blind, calls, words(self.path)['marks'], kept.lost), (False, [1], ['b'], 0))

    def test_neither_the_file_nor_its_copy(self):
        """Копия испорчена, а файл пропал или испорчен тоже: по ним видно, что слова были, — о пропаже говорится, и один раз: при следующем запуске
        это уже новый герой. Испорченное лежит рядом, каким было."""
        for spoil, count in ((zeros, 2), (lambda p: p.unlink(), 1)):
            with self.subTest(spoil=spoil):
                self.first()
                zeros(self.copy)
                bad = self.copy.read_bytes()
                spoil(self.path)
                self.assertEqual([self.open()[0].lost for _ in range(3)], [0, None, None])
                aside = [p.read_bytes() for p in self.path.parent.iterdir()]
                self.assertEqual((len(aside), bad in aside, [n for n in self.beside() if keepfile.BAD not in n]), (count, True, []))
                for p in self.path.parent.iterdir():
                    p.unlink()

    def test_no_room_while_old_news_lies_beside(self):
        """Отложенное не дают убрать, а места на диске больше нет: новое не записано, и программа это говорит, — а появится место, запишет сама."""
        kept, memory = self.first()
        with held(self.path, share=READ):
            memory['marks'].append('b')
            self.assertTrue(kept.save())
        with held(self.wait, share=READ):
            self.assertTrue(kept.save())            # файл записан, отложенное осталось
            memory['marks'].append('c')
            with mock.patch.object(keepfile, 'put', side_effect=OSError(28, 'No space left on device')):
                self.assertFalse(kept.save())
            self.assertEqual((kept.failed.errno, kept.stuck.errno, words(self.path)['marks']), (28, 28, ['a', 'b']))
            kept._next = 0
            kept.again(threading.RLock())
            self.assertEqual((kept.failed, kept.stuck, words(self.path)['marks']), (None, None, ['a', 'b', 'c']))
        self.assertEqual(self.open()[1]['marks'], ['a', 'b', 'c'])

    def test_room_comes_back_while_the_file_is_held(self):
        """Файл занят, а места на диске не было. Место появилось — сказанное ложится рядом само: не ждёт ни нового слова, ни файла. Пробует всё реже."""
        self.first()
        with held(self.path):
            kept, memory = self.open()
            memory['marks'].append('b')
            with mock.patch.object(keepfile, 'put', side_effect=OSError(28, 'No space left on device')) as put, \
                    mock.patch.object(keepfile.time, 'monotonic', side_effect=lambda: clock[0]):
                clock, tries = [100.0], []
                self.assertFalse(kept.save())
                put.reset_mock()
                for clock[0] in (100.4, 100.6, 101.0, 101.7, 102.0, 103.8):
                    self.assertFalse(kept.again(threading.RLock()))
                    tries.append(put.call_count)
                self.assertEqual(tries, [0, 1, 1, 2, 2, 3])         # через 0,5 с, потом 1, потом 2
            kept._next = 0
            self.assertFalse(kept.again(threading.RLock()))
            self.assertEqual((kept.failed, words(self.wait)['now']['marks'], self.open()[1]['marks']), (None, ['a', 'b'], ['a', 'b']))

    def test_a_word_said_while_the_files_are_read(self):
        """Повторное чтение идёт мимо замка, и игрок в это время говорит ещё: сказанное ложится рядом, и прочитанное его не затирает."""
        self.first()
        with held(self.path):
            kept, memory = self.open()
            memory['marks'].append('b')
            self.assertTrue(kept.save())
        real = keepfile.parts

        def parts(path, known=None):
            got = real(path, known)
            memory['marks'].append('c')
            self.assertTrue(kept.save())
            return got
        with mock.patch.object(keepfile, 'parts', parts):
            kept.again(threading.RLock())
        self.assertEqual((memory['marks'], words(self.path)['marks'], self.beside()), (['a', 'b', 'c'], ['a', 'b', 'c'], ['hero.json', 'hero.json.copy']))

    def test_the_order_of_the_news(self):
        """Отложенное читается по порядку номеров; чужое и недописанное за него не принимается. Папку не прочесть — что рядом, неизвестно."""
        self.first()
        for name in ('hero.json.wait-10', 'hero.json.wait', 'hero.json.wait-2', 'hero.json.wait-3.tmp', 'other.json.wait', 'hero.json.waiting'):
            self.path.with_name(name).write_text(json.dumps({'was': {}, 'now': {'marks': [name[10:]]}}), encoding='utf-8')
        self.assertEqual([p.name for p, _ in keepfile.parts(self.path)], ['hero.json.wait', 'hero.json.wait-2', 'hero.json.wait-10'])
        with mock.patch.object(keepfile.os, 'listdir', side_effect=PermissionError(13, 'busy')):
            kept, memory = self.open()
            self.assertEqual((memory['marks'], kept.busy.errno), (['a'], 13))
            memory['marks'].append('b')
            self.assertTrue(kept.save())            # ни одно из лежащих рядом не затёрто
        kept.again(threading.RLock())
        self.assertEqual((words(self.path)['marks'], memory['marks']), (['a', 'wait', 'wait-2', 'b', 'wait-10'], ['a', 'wait', 'wait-2', 'b', 'wait-10']))

    def test_a_look_at_what_is_held(self):
        """Герой, которым не играют («Разбор»): отложенное входит в его слова, а держат его — ответ не точный, спросить ещё раз."""
        kept, memory = self.first()
        with held(self.path, share=READ):
            memory['marks'].append('b')
            kept.save()
            self.assertEqual([(w['marks'], sure) for w, sure in [keepfile.peek(self.path, dict)]], [(['a', 'b'], True)])
            with held(self.wait):
                self.assertEqual([(w['marks'], sure) for w, sure in [keepfile.peek(self.path, dict)]], [(['a'], False)])

    def test_many_troubles(self):
        """Сотня игр подряд: заняты любые из файлов, программу запускают заново и снимают посреди записи. Записанное (save ответил «да») не
        пропадает ни в одной."""
        real, left = os.replace, [None]

        def replace(a, b):
            if left[0] is not None:
                left[0] -= 1
                if left[0] < 0:
                    raise Killed()
            real(a, b)

        def same(memory):
            return sorted(memory['marks']), memory['worn']
        with mock.patch.object(keepfile.os, 'replace', replace), mock.patch.object(keepfile.os, 'fsync', lambda fd: None), \
                mock.patch.object(keepfile, 'SECOND_LOOK', 0), contextlib.redirect_stdout(io.StringIO()):
            for seed in range(100):
                rnd, locks, left[0] = random.Random(seed), {}, None
                kept, memory = self.open()
                want, may = {'marks': [], 'worn': {}}, None     # что сказано; may — программу сняли посреди слова: легло оно или нет, знает диск
                for n in range(rnd.randrange(10, 40)):
                    do = rnd.random()
                    if do < 0.5:
                        before, says = json.loads(json.dumps(want)), rnd.random()
                        gone, slot = rnd.choice(sorted(memory['marks']) or [None]), 's%d' % (n % 2)
                        item = (memory['worn'].get(slot, 0) + rnd.choice((1, 2))) % 3       # не то, что и так надето: в прежнем нового слова нет
                        for w in (memory, want):
                            if says < 0.4:
                                w['marks'].append('m%d' % n)
                            elif says < 0.6:
                                w['marks'][:] = [m for m in w['marks'] if m != gone]
                            elif says < 0.9:
                                w['worn'][slot] = item
                            else:
                                w['worn'].pop('s0', None)
                        left[0] = rnd.randrange(4) if rnd.random() < 0.3 else None
                        try:
                            self.assertTrue(kept.save())
                            left[0] = None
                        except Killed:
                            left[0] = None
                            kept, memory = self.open()
                            may = [same(before), same(want)]
                            if kept.busy is not None:
                                break
                            self.assertIn(same(memory), may, seed)
                            want, may = json.loads(json.dumps(memory)), None
                    elif do < 0.7:
                        free = [p for p in sorted(self.path.parent.iterdir()) if p not in locks and p.suffix != '.tmp']
                        if free:
                            p = rnd.choice(free)
                            locks[p] = held(p, share=rnd.choice((0, READ)))
                            locks[p].__enter__()
                    elif do < 0.8 and locks:
                        locks.pop(rnd.choice(sorted(locks))).__exit__(None, None, None)
                    elif do < 0.9:
                        kept._next = 0
                        kept.again(threading.RLock())
                    else:
                        kept, memory = self.open()
                        if kept.busy is None:
                            self.assertEqual(same(memory), same(want), seed)
                for cm in locks.values():
                    cm.__exit__(None, None, None)
                kept._next = 0
                kept.again(threading.RLock())
                self.assertIn(same(memory), may or [same(want)], seed)
                again, seen = self.open()
                again.save()
                self.assertEqual((same(seen), [n for n in self.beside() if '.wait' in n and not n.endswith('.tmp')]), (same(memory), []), seed)
                for p in self.path.parent.iterdir():
                    p.unlink()

    def test_a_file_that_is_read_but_not_written(self):
        """Файл читается, но не заменяется: новое ложится рядом, раз в паузу программа пробует снова. Одно и то же дважды не пишется."""
        kept, memory = self.first()
        with held(self.path, share=READ):
            memory['marks'].append('b')
            self.assertTrue(kept.save())
            self.assertEqual((words(self.path)['marks'], words(self.wait)['now']['marks']), (['a'], ['a', 'b']))
            self.assertEqual(self.beside(), ['hero.json', 'hero.json.copy', 'hero.json.wait'])      # неудачная подмена следов не оставляет
            with mock.patch.object(keepfile, 'put', side_effect=keepfile.put) as put:
                self.assertTrue(kept.save())
            self.assertEqual([c.args[0] for c in put.call_args_list], [self.path])
            due = kept._next
            with mock.patch.object(keepfile.time, 'monotonic', return_value=due - 0.1):
                kept.save()                     # нажатия и строки лога следующую попытку не отодвигают
            self.assertEqual(kept._next, due)
            with mock.patch.object(keepfile.time, 'monotonic', return_value=due):
                kept.again(threading.RLock())
            self.assertIsNotNone(kept.stuck)
            self.assertEqual(kept._next, due + 2 * keepfile.PAUSES[0])
        with mock.patch.object(keepfile.time, 'monotonic', return_value=due):
            kept.again(threading.RLock())
        self.assertIsNotNone(kept.stuck)        # рано
        kept._next = 0
        kept.again(threading.RLock())
        self.assertEqual((words(self.path)['marks'], kept.stuck, self.beside()), (['a', 'b'], None, ['hero.json', 'hero.json.copy']))

    def test_nothing_is_written_anywhere(self):
        """На диске нет места: программа говорит, что не записано, помнит сама и пишет, когда место появится."""
        kept, memory = self.first()
        memory['marks'].append('b')
        with mock.patch.object(keepfile, 'put', side_effect=OSError(28, 'No space left on device')):
            self.assertFalse(kept.save())
        self.assertEqual((kept.failed.errno, words(self.path)['marks']), (28, ['a']))
        self.assertTrue(kept.save())
        self.assertEqual((kept.failed, words(self.path)['marks']), (None, ['a', 'b']))
        with held(self.path, share=READ):
            self.assertTrue(kept.save())            # всё уже в файле: рядом ничего не ложится
        self.assertEqual(self.beside(), ['hero.json', 'hero.json.copy'])

    def test_a_broken_file_is_kept_and_the_words_come_from_the_copy(self):
        """Одни нули, обрыв посередине, пустой файл, чужое содержимое: слова — из копии, испорченный файл остаётся рядом каким был."""
        for spoil in (zeros, cut, lambda p: p.write_bytes(b''), lambda p: p.write_text('[]', encoding='utf-8'), lambda p: p.write_bytes(b'\xff\xfe\x00')):
            with self.subTest(spoil=spoil):
                self.first()
                spoil(self.path)
                bad = self.path.read_bytes()
                kept, memory = self.open()
                self.assertEqual((memory, kept.lost), ({'marks': ['a'], 'worn': {'weapon': 'Жезл'}}, None))
                self.assertTrue(kept.save())
                self.assertEqual(words(self.path)['marks'], ['a'])
                aside = [p for p in self.path.parent.iterdir() if keepfile.BAD in p.name]
                self.assertEqual([p.read_bytes() for p in aside], [bad])
                for p in self.path.parent.iterdir():
                    p.unlink()

    def test_what_is_lost_is_said(self):
        """Копии нет — пропало всё; копия старше файла — пропало сказанное после неё. Копия того же времени — ничего."""
        for age, lost in ((None, 0), (60.0, 1000.0 - 60.0), (keepfile.SLACK / 2, None), (-60.0, None)):
            with self.subTest(age=age):
                self.first()
                zeros(self.path)
                at(self.path, 1000.0)
                if age is None:
                    self.copy.unlink()
                else:
                    at(self.copy, 1000.0 - age)
                kept, memory = self.open()
                self.assertEqual((kept.lost, memory['marks']), (lost, [] if age is None else ['a']))
                for p in self.path.parent.iterdir():
                    p.unlink()

    def test_a_broken_file_that_is_also_held(self):
        """Испорченный файл не переименовать: он ждёт, как занятый, и не перезаписывается."""
        self.first()
        zeros(self.path)
        bad, lock = self.path.read_bytes(), threading.RLock()
        with held(self.path, share=READ):
            kept, memory = self.open()
            memory['marks'].append('b')
            self.assertTrue(kept.save())
            kept.again(lock)
            self.assertEqual(self.path.read_bytes(), bad)
        kept.again(lock)
        self.assertEqual((memory['marks'], words(self.path)['marks']), (['a', 'b'], ['a', 'b']))
        self.assertEqual([p.read_bytes() for p in self.path.parent.iterdir() if keepfile.BAD in p.name], [bad])

    def test_a_file_that_is_being_written_is_not_broken(self):
        """Другая программа пишет файл прямо сейчас (возвращает его из облака): прочитанное наполовину — не порча."""
        self.first()
        whole, reads = self.path.read_bytes(), []
        real = keepfile.read

        def read(path, kind):
            reads.append(path)
            try:
                return real(path, kind)
            finally:
                self.path.write_bytes(whole)
        self.path.write_bytes(whole[:40])
        with mock.patch.object(keepfile, 'read', read):
            _, memory = self.open()
        self.assertEqual((reads[:2], memory['marks'], self.beside()), ([self.path] * 2, ['a'], ['hero.json', 'hero.json.copy']))

    def test_a_missing_file_comes_back_from_the_copy(self):
        """Файл пропал (программу закрыли, когда испорченный уже отставлен, а новый ещё не записан): слова — из копии."""
        self.first()
        self.path.unlink()
        kept, memory = self.open()
        self.assertEqual((memory['marks'], kept.lost), (['a'], None))

    def test_the_names_beside(self):
        """Ни копия, ни отложенное не кончаются на .json: их не примут за файл героя ни эта программа, ни прежние."""
        self.first()
        zeros(self.path)
        with held(self.path, share=READ):
            kept, memory = self.open()
            memory['marks'].append('b')
            kept.save()
        kept, _ = self.open()
        kept.save()
        self.path.with_name('hero.json.wait').write_text('{}', encoding='utf-8')
        self.assertEqual(len(self.beside()), 4)
        self.assertEqual([p.name for p in self.path.parent.glob('*.json')], ['hero.json'])

    def test_reading_waits_outside_the_lock(self):
        """Повторное чтение не держит замок программы: ввод игрока его не ждёт."""
        self.first()
        with held(self.path):
            kept, _ = self.open()
        lock, seen = threading.Condition(), []
        real = keepfile.look

        def look(path, kind, copy=True):
            seen.append(lock._is_owned())
            return real(path, kind)
        with mock.patch.object(keepfile, 'look', look):
            kept.again(lock)
        self.assertEqual((seen, kept.busy), ([False], None))


class JoinTest(unittest.TestCase):
    """Сказанное, пока файл не давался, и то, что в нём было."""

    def test_new_is_added_and_the_rest_stays(self):
        for was, now, theirs, want in (
                ([], ['b'], ['a'], ['a', 'b']),                                         # журнал прирастает
                (['a'], ['a', 'b'], ['a', 'c'], ['a', 'c', 'b']),                       # и там, и там новое
                (['a', 'b'], ['b'], ['a', 'b', 'c'], ['b', 'c']),                       # снятое снято
                ([1], [1], [1, 2], [1, 2]),                                             # нового нет — как в файле
                ({'w': {}}, {'w': {'x': {'n': 1}}}, {'w': {'x': {'n': 9, 'rune': 1}, 'y': 2}}, {'w': {'x': {'n': 1}, 'y': 2}}),   # предмет — целиком
                ({'w': {'x': 1}}, {'w': {}}, {'w': {'x': 1, 'y': 2}, 'z': 3}, {'w': {'y': 2}, 'z': 3}),
                ({'told': False}, {'told': True}, {'told': False, 'new': 1}, {'told': True, 'new': 1})):
            with self.subTest(was=was, now=now):
                self.assertEqual(keepfile.join(was, now, theirs), want)


class CopiesTest(unittest.TestCase):
    """Копия — до самого диска и мимо нажатия."""

    def setUp(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'hero.json.copy'

    def test_the_copy_reaches_the_disk_before_it_replaces_the_old_one(self):
        """Отключение питания не портит копию вместе с файлом: сначала запись до диска, потом подмена. Сам файл диска не ждёт."""
        order = []
        with mock.patch('os.fsync', side_effect=lambda fd: order.append('fsync')), \
                mock.patch('os.replace', side_effect=lambda a, b: order.append('replace')):
            keepfile.put(self.path, '{}', sure=True)
            keepfile.put(self.path, '{}')
        self.assertEqual(order, ['fsync', 'replace', 'replace'])

    def test_the_press_does_not_wait_for_the_disk(self):
        """Диск занят: нажатие уже ответило, а в копию ляжет последнее сказанное, без промежуточных."""
        disk, texts, real = threading.Event(), [], keepfile.put
        copies = keepfile.Copies()
        copies.apart = True

        def slow(path, text, sure=False):
            texts.append(text)
            disk.wait(30)
            real(path, text, sure)
        with mock.patch.object(keepfile, 'put', slow):
            for n in range(5):
                self.assertTrue(copies.put(self.path, str(n)))
            self.assertFalse(self.path.exists())
            disk.set()
            self.assertTrue(copies.flush(30))
        self.assertEqual((self.path.read_text(), texts[-1], len(texts) <= 3), ('4', '4', True))

    def test_the_program_waits_for_the_copies_when_it_ends(self):
        """Копии пишет свой поток, и с программой он кончается: выходя, она ждёт, пока последние слова лягут и в копию, — у окна и у сервера."""
        order = []
        with mock.patch.object(desktop.os, '_exit', side_effect=order.append), mock.patch.object(keepfile, 'copies') as copies:
            copies.flush.side_effect = lambda *a: order.append('copies')
            desktop.leave(3)
            with mock.patch.object(server, 'prepare', return_value=()), mock.patch.object(server, 'serve', side_effect=KeyboardInterrupt):
                self.assertEqual(server.main([]), 0)
        self.assertEqual(order, ['copies', 3, 'copies'])
        self.assertEqual(Path(desktop.__file__).read_text(encoding='utf-8').count('os._exit('), 1)      # другого выхода у программы нет

    def test_the_same_words_only_mark_the_time(self):
        """Слова прежние: копия не переписывается, а время у неё — нынешнее, иначе она считалась бы устаревшей. Удалили её — пишется снова."""
        copies = keepfile.Copies()
        copies.put(self.path, '{}')
        at(self.path, 1000.0)
        with mock.patch.object(keepfile, 'put', side_effect=AssertionError('переписана')):
            self.assertTrue(copies.put(self.path, '{}'))
        self.assertGreater(self.path.stat().st_mtime, 1000.0)
        self.path.unlink()
        self.assertTrue(copies.put(self.path, '{}'))
        self.assertEqual(self.path.read_text(), '{}')

    def test_a_copy_that_was_held_is_written_later(self):
        copies = keepfile.Copies()
        copies.apart, copies._pause = True, 0.01
        fails, real = [OSError(13, 'busy')] * 2, keepfile.put

        def put(*a, **k):
            if fails:
                raise fails.pop()
            real(*a, **k)
        with mock.patch.object(keepfile, 'put', put):
            copies.put(self.path, '{"n": 1}')
            self.assertTrue(copies.flush(30))
        self.assertEqual(words(self.path), {'n': 1})


@unittest.skipUnless(os.name == 'nt', 'занятые файлы Windows')
class HeroTest(Lib):
    """Настоящая программа: герой A, за ним герой B; планов в библиотеке два."""

    def setUp(self):
        super().setUp()
        self.plan('dov', 'HC SSF · DoV', 'Druid')
        self.plan('witch', 'Ведьма')
        self.runs = self.root / 'runs'

    def program(self, **more):
        return self.start(**more)

    def second(self, app):
        """Игрок начал второго героя."""
        self.more_log(ln('20:59:00', CHAR_SCREEN), area('21:00:00', 1, 'G1_1', 'Берег реки'), ln('21:05:00', ': Второй (Монах) достигает 2 уровня'))
        self.log_on(app)

    def log_on(self, app):
        with app.cond:
            app.poll_log()

    def told(self, app, picks='x1'):
        """Отметка, надетое и выбор атрибута — у героя, которым играют."""
        with app.cond:
            app.run.worn['weapon'] = dict(WAND)
            app.run.picks[picks] = 'str'
            self.assertTrue(app.mark('bomb', 2))
            app.save_run()
        return app._run_path()

    def has(self, app):
        return [m['goal'] for m in app.run.marks], sorted(app.run.worn), sorted(app.run.picks)

    def saved(self, path):
        d = words(path)
        return [m['goal'] for m in d['marks']], sorted(d['worn']), sorted(d['picks'])

    def zones(self, rid):
        return [e['code'] for e in words(self.runs / (rid + '.json'))['events'] if e['type'] == 'zone']

    def test_busy_at_the_start(self):
        """Файл героя занят, когда программа поднимается: прежде отметки стирались следующей же записью."""
        for copy in (True, False):
            with self.subTest(copy=copy):
                app = self.program()
                path = self.told(app, 'x%d' % copy)
                want = self.has(app)
                was = path.read_bytes()
                if not copy:
                    keepfile.beside(path, keepfile.COPY).unlink()
                with held(path):
                    app = self.program()
                    self.assertEqual(self.has(app), want if copy else ([], [], []))
                    self.more_log(ln('20:%d:00' % (12 + copy), ': Герой (Чародейка) достигает %d уровня' % (2 + copy)))
                    self.log_on(app)                    # лог идёт: каждая строка записывает файл
                    app.again()
                    with app.cond:
                        app.run.picks['y%d' % copy] = 'dex'
                        app.save_run()
                self.assertEqual(path.read_bytes(), was)
                app.again()
                self.assertEqual(self.has(app), (want[0], want[1], sorted([*want[2], 'y%d' % copy])))
                self.assertEqual(self.saved(path), self.has(app))
                self.assertEqual(len(words(path)['events']), len(app.run.events))
                self.assertEqual(app.lost, {})

    def test_busy_when_the_hero_changes(self):
        """Игрок вернулся к прежнему герою, а его файл занят: программа, которая этот файл уже вела, слова помнит; запущенная позже — ждёт файла."""
        app = self.program()
        a = self.told(app)
        want = self.has(app)
        self.second(app)
        self.assertEqual((app.run.id, self.has(app)), (B, ([], [], [])))
        self.more_log(ln('21:30:00', CHAR_SCREEN), area('21:31:00', 2, 'G1_2', 'Клирфелл'))
        self.log_on(app)
        keepfile.beside(a, keepfile.COPY).unlink()
        was = a.read_bytes()
        late = self.program()
        with held(a):
            for app, seen in ((app, want), (late, ([], [], []))):
                with app.cond:
                    self.assertTrue(app.switch_run(A))
                self.assertEqual((app.run.id, self.has(app)), (A, seen))
            self.assertEqual(app.kept[a].blind, True)
        self.assertEqual(a.read_bytes(), was)
        app.again()
        self.assertEqual((self.has(app), self.saved(a)), (want, want))
        # отметки второго героя — его: чужого в его файле нет
        self.assertEqual(self.saved(self.runs / (B + '.json')), ([], [], []))

    def test_words_do_not_depend_on_the_log(self):
        """Файлы читаются раньше лога, а пишутся и до него, и после. Слово, в которое подмешано известное из лога, стало бы другим словом — и снятое
        вернулось бы."""
        app = self.program()
        self.told(app)
        self.second(app)
        self.more_log(ln('21:30:00', CHAR_SCREEN), area('21:31:00', 2, 'G1_2', 'Клирфелл'))
        self.log_on(app)
        with app.cond:
            self.assertTrue(app.switch_run(A))
            app.bind_plan('witch')
            self.assertTrue(app.mark_gone({'run': B, 'on': True}))
            app.atlas_had[A], app.atlas_links[B] = ['n1'], A
            self.assertTrue(app.save_atlas_words())
        before, real = {}, server.App.poll_log

        def poll_log(self_, *a, **k):
            for path, kept in list(self_.kept.items()):
                before.setdefault(path.name, kept.text())
            return real(self_, *a, **k)
        with mock.patch.object(server.App, 'poll_log', poll_log):
            app = self.program()
        self.assertEqual(sorted(before), ['atlas.json', 'gone.json', 'plans.json', 'switches.json'])
        self.assertEqual({path.name: kept.text() for path, kept in app.kept.items() if path.name in before}, before)
        self.assertNotIn('[]', before.values())

    def test_a_hero_that_came_back(self):
        """Героя вернули из погибших, пока gone.json не записывается, и программу закрыли: он вернулся и для следующего запуска."""
        app = self.program()
        self.second(app)
        path = self.runs / 'gone.json'
        with app.cond:
            self.assertTrue(app.mark_gone({'run': A, 'on': True}))
        path.write_text(json.dumps([{'run': A, 'started': '2026-11-11 20:07:03'}]), encoding='utf-8')     # так его писала прежняя программа
        app = self.program()
        self.assertEqual(app.gone, {A})
        with held(path, share=READ):
            with app.cond:
                self.assertTrue(app.mark_gone({'run': A, 'on': False}))
            self.assertEqual((app.gone, self.program().gone), (set(), set()))
        self.assertEqual((self.program().gone, words(path)), (set(), []))

    def test_the_heroes_change_while_the_files_are_asked_again(self):
        """Цикл обходит файлы, а страница в этот миг сменила героя, и файлов стало больше: на этом цикл, который читает лог, раньше кончался."""
        app = self.program()
        asked, files = [], dict(app.kept)

        class Page:
            again, lost = staticmethod(asked.append), None

            @property
            def path(self):
                app.kept[Path('hero-%d.json' % len(app.kept))] = files[next(iter(files))]
                return Path('page.json')
        app.kept = {Path('page.json'): Page(), **files}
        app.again()
        self.assertEqual((len(asked), len(app.kept)), (1, len(files) + 2))

    def test_busy_while_the_log_goes_on(self):
        """Файл заняли посреди игры: программа прочла его раньше, и отметка, и новая строка лога ложатся рядом."""
        app = self.program()
        path = self.told(app)
        with held(path):
            with app.cond:
                app.run.picks['x2'] = 'int'
                app.save_run()
            self.more_log(area('20:30:00', 3, 'G1_4', 'Грязевая нора'))
            self.log_on(app)
            self.assertEqual(self.has(app)[2], ['x1', 'x2'])
        app.kept[path]._next = 0
        app.again()
        self.assertEqual((self.saved(path)[2], self.zones(A)[-1]), (['x1', 'x2'], 'G1_4'))
        self.assertFalse(keepfile.beside(path, keepfile.WAIT).exists())

    def test_the_log_is_read_again_while_the_file_is_busy(self):
        """Лог перечитали с начала (сменилась папка игры): герой — новый объект, а сказанное, которое ждёт файла, при нём."""
        app = self.program()
        path = self.told(app)
        with held(path):
            with app.cond:
                app.run.picks['x2'] = 'int'
                app.save_run()
                app.replay()
            self.assertEqual(self.has(app)[2], ['x1', 'x2'])
        app.kept[path]._next = 0
        app.again()
        self.assertEqual((self.has(app)[2], self.saved(path)[2]), (['x1', 'x2'], ['x1', 'x2']))

    def test_a_hero_whose_file_was_not_read(self):
        """Записать просят героя, файл которого этот его забег не читал (герой прежний или лог перечитан): сказанное раньше остаётся."""
        app = self.program()
        path = self.told(app)
        self.second(app)
        app = self.program()
        with app.cond:
            run = app.runs[A]
            run.picks['x2'] = 'int'
            app.save_run(run)
            self.assertEqual(self.saved(path), (['bomb'], ['weapon'], ['x1', 'x2']))
            app.replay()
            run.picks['x3'] = 'dex'
            app.save_run(run)
        self.assertEqual(self.saved(path), (['bomb'], ['weapon'], ['x1', 'x2', 'x3']))

    def test_the_log_is_read_again_and_nothing_was_written(self):
        """На диске нет места, новое — только в памяти, и в этот миг лог перечитан: сказанное переходит к новому объекту героя."""
        app = self.program()
        path = self.told(app)
        with app.cond, mock.patch.object(keepfile, 'put', side_effect=OSError(28, 'No space left on device')):
            app.run.picks['x2'] = 'int'
            with contextlib.redirect_stdout(io.StringIO()) as journal:
                for _ in range(3):
                    app.save_run()
            self.assertEqual(journal.getvalue().count('Не удалось сохранить данные героя'), 1)      # в журнале беда — одной строкой
            app.replay()
            self.assertEqual(self.has(app)[2], ['x1', 'x2'])
        with app.cond:
            app.save_run()
        self.assertEqual(self.saved(path)[2], ['x1', 'x2'])

    def test_a_broken_file(self):
        """Одни нули и обрыв посередине: сказанное — из копии, лог программа прочла сама, испорченный файл цел."""
        for spoil in (zeros, cut):
            with self.subTest(spoil=spoil.__name__):
                app = self.program()
                path = self.told(app)
                want = self.has(app)
                spoil(path)
                bad = path.read_bytes()
                app = self.program()
                app.again()
                self.assertEqual((self.has(app), self.saved(path), app.lost), (want, want, {}))
                self.assertIn(bad, [p.read_bytes() for p in self.runs.iterdir() if keepfile.BAD in p.name])

    def test_what_is_lost_waits_for_the_player(self):
        """Копии нет: отметки пропали. Программа помнит это до тех пор, пока игрок не прочтёт, — и после перезапуска."""
        settings = self.root / 'settings.json'
        app = self.program()
        path = self.told(app)
        zeros(path)
        keepfile.beside(path, keepfile.COPY).unlink()
        app = self.program()
        app.settings_path = settings
        with app.cond:
            app.replay()                # лог перечитан, а о потере ещё не сказано
        app.load_lost()
        self.assertEqual((self.has(app), app.lost), (([], [], []), {A + '.json': 0}))
        app = self.program()
        app.settings_path = settings
        app.load_lost()
        self.assertEqual(app.lost, {A + '.json': 0})

    def test_what_is_lost_is_written_at_once(self):
        """Испорченный файл отпустили: о пропавшем на диске написано с того же круга. Закроют программу тут же — скажет следующий запуск: испорченный
        файл уже отставлен, и по нему этого не узнать."""
        app = self.program()
        path, settings = self.told(app), self.root / 'settings.json'
        zeros(path)
        keepfile.beside(path, keepfile.COPY).unlink()
        with held(path, share=READ):
            app = self.program()
            app.settings_path = settings
            app.again()
            self.assertEqual((app.lost, settings.exists()), ({}, False))
        app.again()
        self.assertEqual((app.lost, words(settings)['lost']), ({A + '.json': 0},) * 2)

    def test_who_is_playing(self):
        """switches.json занят: программа не знает, что игрок вернулся к герою A, — а узнав, перечитывает лог."""
        app = self.program()
        self.told(app)
        self.second(app)
        self.more_log(ln('21:30:00', CHAR_SCREEN), area('21:31:00', 2, 'G1_2', 'Клирфелл'))
        self.log_on(app)
        with app.cond:
            self.assertTrue(app.switch_run(A))
        path = self.runs / 'switches.json'
        keepfile.beside(path, keepfile.COPY).unlink()
        was = path.read_bytes()
        with held(path):
            app = self.program()
            self.assertEqual(app.run.id, B)
        app.again()
        self.assertEqual((app.run.id, self.has(app)[0], path.read_bytes()), (A, ['bomb'], was))
        # строки лога, которые программа отдала было герою B, — снова у героя A и в его файле
        self.assertEqual([self.zones(r)[-1] for r in (A, B)], ['G1_2', 'G1_1'])

    def test_whose_plan(self):
        """plans.json занят, и в этот миг начат новый герой: план даётся ему, когда файл прочтён, — план прежнего героя, а не первый в библиотеке."""
        app = self.program()
        with app.cond:
            self.assertEqual(app.bind_plan('witch'), (True, []))
        path = self.runs / 'plans.json'
        keepfile.beside(path, keepfile.COPY).unlink()
        with held(path):
            app = self.program()
            self.second(app)
            self.assertEqual((app.run.id, app.run_plans), (B, {}))
        self.assertEqual([(r['run'], r['plan']) for r in words(path)], [(A, 'witch')])
        app.again()
        self.assertEqual([(r['run'], r['plan']) for r in words(path)], [(A, 'witch'), (B, 'witch')])
        self.assertEqual((app.active.id, words(app._run_path())['planId']), ('witch', 'witch'))

    def test_the_players_choice_while_the_plans_are_busy(self):
        """Игрок выбрал план, пока plans.json занят: выбор его и остаётся, планы других героев целы."""
        app = self.program()
        with app.cond:
            app.bind_plan('witch')
        path = self.runs / 'plans.json'
        keepfile.beside(path, keepfile.COPY).unlink()
        with held(path):
            app = self.program()
            self.second(app)
            with app.cond:
                self.assertEqual(app.bind_plan('dov'), (True, []))
        app.again()
        self.assertEqual([(r['run'], r['plan']) for r in words(path)], [(A, 'witch'), (B, 'dov')])
        self.assertEqual(app.active.id, 'dov')

    def test_the_gone_and_the_atlas(self):
        """gone.json и atlas.json: занятый файл дополняется, испорченный берётся из копии."""
        app = self.program()
        self.second(app)
        with app.cond:
            self.assertTrue(app.mark_gone({'run': A, 'on': True}))
            app.atlas_had[A] = ['n1']
            self.assertTrue(app.save_atlas_words())
        gone, atlas = self.runs / 'gone.json', self.runs / 'atlas.json'
        with held(gone, atlas):
            app = self.program()
            self.assertEqual((app.gone, app.atlas_had), ({A}, {A: ['n1']}))
            with app.cond:
                app.atlas_had[B] = ['n2']
                self.assertTrue(app.save_atlas_words())
        app.again()
        self.assertEqual(words(atlas)['had'], {A: ['n1'], B: ['n2']})
        for path in (gone, atlas):
            zeros(path)
        app = self.program()
        self.assertEqual((app.gone, app.atlas_had), ({A}, {A: ['n1'], B: ['n2']}))

    def test_the_time_of_a_hero_whose_file_is_busy(self):
        """Файл другого героя занят: его паузы — из копии, а нет её — время героя не запоминается и считается снова."""
        app = self.program()
        with app.cond:
            app.run.hold += [{'ts': app.run.started + 10, 'on': True}]
            app.save_run()
        path = app._run_path()
        self.second(app)
        keepfile.beside(path, keepfile.COPY).unlink()
        app = self.program()
        with held(path):
            busy = {r['id']: r['spent'] for r in app.run_list()}[A]
        free = {r['id']: r['spent'] for r in app.run_list()}[A]
        self.assertGreater(busy, free)

    def test_the_earlier_program_reads_the_file(self):
        """Файл героя — тот же, что писала прежняя программа: те же поля, без копии и отложенного."""
        app = self.program()
        d = words(self.told(app))
        self.assertEqual(sorted(d), sorted((
            'id', 'started', 'startedText', 'events', 'marks', 'moves', 'hold', 'worn', 'cannotLine', 'picks', 'off', 'gemSockets',
            'gemSocketsAt', 'socketGemLevels', 'sockets', 'planId', 'plan')))
        self.assertEqual((d['id'], d['startedText'], d['planId'], d['plan']['title']), (A, core.fmt_ts(d['started']), 'dov', 'HC SSF · DoV'))

    def test_wrong_things_in_the_file(self):
        """Файл читается, но записано в нём не то: герой поднимается с тем, что понятно, а не падает."""
        app = self.program()
        path = self.told(app)
        d = words(path)
        d.update(marks=[1, None, {'goal': 'bomb', 'status': 2, 'ts': 1}], moves={}, hold='x', worn=[1], picks={'x1': 'str', 'x2': 7}, off=None,
                 gemSockets={'a': 'b'}, sockets=[{'skill': 1}], gemSocketsAt=[], socketGemLevels={'a': 99})
        path.write_text(json.dumps(d), encoding='utf-8')
        app = self.program()
        self.assertEqual(self.has(app), (['bomb'], [], ['x1']))
        for text in (json.dumps(d), json.dumps(dict(d, marks={}, moves=3, hold=4, worn=5, picks=6, sockets=7))):
            path.write_text(text, encoding='utf-8')
            self.assertEqual(self.program().review_run(A).hold, [])
        self.second(app)                                                        # тот же файл — уже не у героя, которым играют
        path.write_text(text, encoding='utf-8')
        self.assertEqual((app.review_run(A).moves, app.review_run(A).hold), ([], []))


@unittest.skipUnless(os.name == 'nt', 'занятые файлы Windows')
class PlansTest(Lib):
    """Файлы плана держит другая программа: план есть, и список планов это знает."""

    def setUp(self):
        super().setUp()
        self.plan('dov', 'HC SSF · DoV', 'Druid')
        self.plan('witch', 'Ведьма')
        self.want = [('dov', 'HC SSF · DoV', 'Druid'), ('witch', 'Ведьма', 'Sorceress')]
        self.build, self.manifest = self.plans / 'witch' / 'build.json', self.plans / 'witch' / 'plan.json'

    def rows(self, app):
        return [(p['id'], p['title'], p['cls']) for p in app.library()]

    def test_the_list_keeps_a_busy_plan(self):
        """Билд или оглавление заняты, когда список перечитывается: строка плана — прежняя, а не имя его папки, и плана не становится меньше."""
        app = self.start()
        self.assertEqual(self.rows(app), self.want)
        for path in (self.build, self.manifest):
            st = path.stat()
            os.utime(path, (st.st_atime, st.st_mtime + 5))
            with held(path):
                self.assertEqual(self.rows(app), self.want)
            self.assertEqual(self.rows(app), self.want)

    def test_a_plan_busy_from_the_start_gets_its_name_later(self):
        """Файл занят с самого запуска: план в списке назван папкой, пока его не отпустят, — и страницы узнают название сами."""
        for path in (self.build, self.manifest):
            with self.subTest(path=path.name):
                app = self.start()
                app._lib = {}
                with held(path):
                    self.assertEqual(self.rows(app), [self.want[0], ('witch', 'witch', None)])
                    app.again()
                    seq = app.version
                app.again()
                self.assertEqual((app.version, self.rows(app)), (seq + 1, self.want))
                app.again()
                self.assertEqual(app.version, seq + 1)

    def test_the_hero_keeps_the_plan(self):
        """Оглавление плана героя занято: герой идёт по нему же, а новый герой получает его, а не первый план библиотеки — раньше это было навсегда."""
        app = self.start()
        with app.cond:
            self.assertEqual(app.bind_plan('witch'), (True, []))
        with held(self.manifest):
            self.assertEqual(app.plan_of(A), 'witch')
            self.more_log(ln('20:59:00', CHAR_SCREEN), area('21:00:00', 1, 'G1_1', 'Берег реки'))
            with app.cond:
                app.poll_log()
            self.assertEqual((app.run.id, app.run_plans[B]['plan'], app.active.id), (B, 'witch', 'witch'))

    def test_the_same_plan_is_not_added_twice(self):
        """Чьё-то оглавление занято, и чья в нём метка, не узнать: присланный план не добавляется — может быть, он и есть этот."""
        data = json.loads(json.dumps(planlib.bundle(self.plans, 'witch')))
        app = self.start()
        app._lib = {}
        with held(self.manifest):
            self.assertRaises(OSError, planlib.same, self.plans, data)
            res = app.import_plan({'import': data, 'file': 'witch.plan.json'})
            self.assertEqual((res['ok'], len(app.library())), (False, 2))
            self.assertIn('нет доступа к «plan.json»', str(res['problems'][0]))
            # план, метка которого читается, узнаётся и тогда
            self.assertEqual(planlib.same(self.plans, planlib.bundle(self.plans, 'dov'))['id'], 'dov')
        self.assertEqual(planlib.same(self.plans, data)['id'], 'witch')

    def test_a_busy_plan_is_not_called_missing(self):
        """Копия, файл для обмена, новая версия, запись каталога: «нет доступа», а не «плана нет». Названием плана имя папки не становится."""
        data = planlib.bundle(self.plans, 'dov')
        for call in (lambda: planlib.copy(self.plans, 'witch'), lambda: planlib.bundle(self.plans, 'witch'), lambda: planlib.files(self.plans, 'witch'),
                     lambda: planlib.replace(self.plans, 'witch', data, '', backup_dir=self.root / 'backup')):
            with held(self.manifest):
                self.assertRaises(OSError, call)
        with held(self.build):
            self.assertRaises(OSError, planlib.copy, self.plans, 'witch')
            self.assertRaises(OSError, planlib.bundle, self.plans, 'witch')
        self.assertEqual(sorted(p.name for p in self.plans.iterdir()), ['dov', 'witch'])
        self.assertRaises(ValueError, planlib.bundle, self.plans, 'nobody')

    def test_the_print_of_a_busy_plan_is_asked_again(self):
        """Отпечаток плана (менялся ли план из каталога), который не прочесть, не запоминается."""
        app = self.start()
        with held(self.build):
            self.assertIsNone(app._bundle_sha('witch'))
        sha = app._bundle_sha('witch')
        self.assertEqual((len(sha), sha), (64, planlib.bundle_sha(self.plans, 'witch')))
        with mock.patch.object(planlib, 'bundle_sha', side_effect=AssertionError('считается снова')):
            self.assertEqual(app._bundle_sha('witch'), sha)

    def test_the_ready_plans_do_not_come_again(self):
        """Готовые планы кладутся только в пустую библиотеку: библиотека из одного занятого плана не пуста."""
        data = self.root / 'data'
        (data / 'plans').mkdir(parents=True)
        os.replace(self.plans / 'witch', data / 'plans' / 'witch')
        with held(data / 'plans' / 'witch' / 'plan.json'):
            self.assertEqual(desktop.seed_plans(data, self.plans), [])
        self.assertEqual([p.name for p in (data / 'plans').iterdir()], ['witch'])


@unittest.skipUnless(os.name == 'nt', 'занятые файлы Windows')
class SettingsTest(Lib):
    def setUp(self):
        super().setUp()
        self.path = self.root / 'settings.json'
        appsettings.update(self.path, gameDir='D:\\PoE2', overlay=True)

    def fresh(self):
        """Программа поднялась заново: настроек в памяти ещё нет."""
        appsettings._files.pop(self.path, None)

    def test_busy(self):
        with held(self.path), mock.patch.object(appsettings, 'PATIENCE', 0.0):
            self.fresh()
            keepfile.beside(self.path, keepfile.COPY).unlink()
            self.assertEqual(appsettings.load(self.path), {})
            appsettings.update(self.path, overlay=False)
        self.assertEqual(appsettings.load(self.path), {'gameDir': 'D:\\PoE2', 'overlay': False})
        self.assertEqual(words(self.path), {'gameDir': 'D:\\PoE2', 'overlay': False})

    def test_a_short_hold_at_the_start_is_waited_out(self):
        """Настройки нужны сразу: файл, который отпустят через мгновение, дождались."""
        keepfile.beside(self.path, keepfile.COPY).unlink()
        self.fresh()
        free, tries, real = threading.Event(), [], keepfile.look

        def look(path, kind, copy=True):
            tries.append(path)
            if len(tries) == 3:
                free.set()
            return real(path, kind, copy) if free.is_set() else (None, PermissionError(13, 'busy'))
        with mock.patch.object(keepfile, 'look', look), mock.patch.object(appsettings, 'PATIENCE', 30.0):
            self.assertEqual(appsettings.load(self.path)['gameDir'], 'D:\\PoE2')
        self.assertEqual(len(tries), 3)

    def test_broken(self):
        for spoil in (zeros, cut):
            self.fresh()
            spoil(self.path)
            self.assertEqual(appsettings.load(self.path), {'gameDir': 'D:\\PoE2', 'overlay': True})
            self.assertEqual(words(self.path), {'gameDir': 'D:\\PoE2', 'overlay': True})

    def test_not_written(self):
        """Настройка не записалась: об этом сказано, а сама она в силе и ляжет в файл, когда будет место."""
        with mock.patch.object(keepfile, 'put', side_effect=OSError(28, 'No space left on device')):
            self.assertRaises(OSError, appsettings.update, self.path, overlay=False)
            self.assertIs(appsettings.load(self.path)['overlay'], False)
        self.assertIs(words(self.path)['overlay'], True)
        appsettings.update(self.path, window=[1, 2])
        self.assertEqual(words(self.path), {'gameDir': 'D:\\PoE2', 'overlay': False, 'window': [1, 2]})

    def test_reading_writes_nothing(self):
        path = self.path.with_name('other.json')
        for _ in range(3):
            self.assertEqual(appsettings.load(path), {})
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.startswith('other')], [])


if __name__ == '__main__':
    unittest.main()
