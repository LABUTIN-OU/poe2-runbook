# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Настройки программы на этом компьютере: файл settings.json в папке данных игрока.

Что в нём: gameDir — папка игры, которую программа нашла или которую указал игрок; window — размер и место окна
программы; updates, overlay… — что игрок выбрал в окне «Настройки». Файл читается и пишется, как все файлы со словами игрока (keepfile):
занятый другой программой не перезаписывается, испорченный берётся из копии.
"""
import threading
import time
from pathlib import Path

import keepfile

PATIENCE = 1.0          # с: настройки нужны программе сразу, при запуске, — столько ждём, пока файл отпустят
_lock = threading.Lock()
_files = {}             # путь -> (файл keepfile.Kept, настройки в памяти)


def _file(path):
    """Файл настроек и настройки, прочитанные из него только что."""
    path = Path(path)
    if path not in _files:
        box = {}

        def take(words):
            box.clear()
            box.update(words)
        _files[path] = (keepfile.Kept(path, dict, take, lambda: box), box)
    _files[path][0].load()
    return _files[path]


def load(path):
    """Настройки из файла; нет файла — пустые. Занят — какими программа их знает."""
    if not path:
        return {}
    until = time.monotonic() + PATIENCE
    while True:
        with _lock:
            file, box = _file(path)
            if not file.blind or time.monotonic() >= until:
                return dict(box)
        time.sleep(0.05)


def kept(path):
    """Файл настроек, каким его ведёт программа (keepfile.Kept). Без пути, и пока его не читали, — None."""
    return _files.get(Path(path), (None,))[0] if path else None


def update(path, **values):
    """Записывает значения в файл настроек, остальное в нём оставляет как было. Без пути — ничего не делает. Не записалось — OSError."""
    if not path:
        return
    with _lock:
        file, box = _file(path)
        box.update(values)
        if not file.save():
            raise file.failed
