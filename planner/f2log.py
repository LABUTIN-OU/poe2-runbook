# -*- coding: utf-8 -*-
"""Журнал ответов F2 — файл f2.log рядом с program.log: что игрок копировал и что ответило окно.

Спорное слово окна разбирают по нему: та же вещь, тот же герой, любая версия программы. Проверка на выдуманных вещах
таких ошибок не видит — игрок копирует не то, что придумал бы проверяющий.

Строка — один JSON, видов два:
  {"at", "run", "worn": {место: запись}}          что на герое; пишется перед ответом, когда надетое переменилось;
  {"at", "run", "v", "text", "rows", "answer"}    ответ: текст вещи, каким его дала игра, и слово, причина и проценты каждой
                                                  строки окна. Ответ о той же копии переменился — ещё одна строка.
Файл остаётся на компьютере игрока. Дорос до LIMIT — становится f2.1.log, а прежний f2.1.log уходит. Пишет отдельный поток:
диск ответа окна не задерживает; не записалось — программа работает дальше."""
import contextlib
import json
import os
import queue
import threading
from pathlib import Path

NAME, OLD = 'f2.log', 'f2.1.log'
LIMIT = 4 * 1024 * 1024         # байтов: несколько тысяч ответов
HERO = 'hero_'                  # строки окна об итоге героя: hero_survival, hero_damage


def said(cp):
    """Что окно ответило о копии cp: слово и причина окна и каждой его строки, у строки — ещё проценты героя."""
    def word(a):
        return {k: a[k] for k in ('kind', 'why', 'mode', 'row') if a.get(k) is not None} if a else None
    rows = []
    for r in cp.get('rows') or ():
        lines = (r.get('st') or {}).get('lines') or ()
        rows.append({'row': r.get('row'), 'key': r.get('key'), 'verdict': r.get('verdict'), 'answer': word(r.get('answer')),
                     'hero': {x['id']: x.get('rel') for x in lines if str(x.get('id')).startswith(HERO)}})
    return {'answer': word(cp.get('answer')), 'pick': cp.get('pick'), 'rows': rows}


class Journal:
    """Журнал в папке folder. note — под замком программы, запись — в своём потоке."""

    def __init__(self, folder):
        self.path = Path(folder) / NAME
        self.lines = queue.SimpleQueue()
        self.thread = None
        self.worn = self.last = None        # чьё надетое записано последним; последний записанный ответ

    def note(self, run, item, text, answer, version):
        """Ответ answer (said) о копии item с текстом text у героя run. -> записан ли: тот же ответ второй раз не пишется."""
        now = json.dumps(answer, ensure_ascii=False, separators=(',', ':'), default=str)
        if self.last == (item.get('at'), now):
            return False
        self.last = (item.get('at'), now)
        worn = (run.id, tuple(sorted((k, str((e or {}).get('at'))) for k, e in run.worn.items())))
        if worn != self.worn:
            self.worn = worn
            self._put({'at': item.get('at'), 'run': run.id, 'worn': run.worn})
        self._put(dict({'at': item.get('at'), 'run': run.id, 'v': version, 'text': text}, **answer))
        return True

    def _put(self, row):
        self.lines.put(json.dumps(row, ensure_ascii=False, separators=(',', ':'), default=str) + '\n')
        if self.thread is None:
            self.thread = threading.Thread(target=self._write, name='f2 journal', daemon=True)
            self.thread.start()

    def _write(self):
        while True:
            line = self.lines.get()
            if line is None:
                return
            with contextlib.suppress(OSError):
                if self.path.exists() and self.path.stat().st_size > LIMIT:
                    os.replace(self.path, self.path.with_name(OLD))
                with open(self.path, 'a', encoding='utf-8', newline='\n') as f:
                    f.write(line)

    def close(self):
        """Дописать всё, что уже сказано, и закончить поток."""
        if self.thread is not None:
            self.lines.put(None)
            self.thread.join(5)
            self.thread = None
