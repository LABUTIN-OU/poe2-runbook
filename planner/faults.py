# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Почему не вышло — словами для страницы.

Свой отказ программы (raise ValueError(tr('…'))) переводится, а слова Windows и Python — нет: они на языке Windows или по-английски, и в
пути к файлу стоит имя пользователя. Поэтому странице об исключении говорит why, а само оно, с путём и местом в коде, — в журнале."""
import errno
import json
import os
import sys
import traceback

import i18n
from i18n import tr


def place(e, depth=3):
    """Где в программе поднялось исключение e — как называет места журнал (lagwatch.where): «файл:строка функция», глубже — раньше; кадры самого
    Python не в счёт."""
    own = [(f, n) for f, n in traceback.walk_tb(e.__traceback__)
           if (f.f_globals.get('__name__') or '').partition('.')[0] not in sys.stdlib_module_names]
    return ' < '.join('%s:%d %s' % (os.path.basename(f.f_code.co_filename), n, f.f_code.co_name) for f, n in own[:-depth - 1:-1])


def why(e, what):
    """Слова исключения e для отказа: tr('план не записан: %s') % why(e, 'plan not saved'). Свой отказ программы — его слова. Файл, который
    записан не так, — в чём ошибка. Прочее — что случилось и имя файла; тогда в журнал идёт строка what (по-английски: что не вышло; None —
    журнал об этом исключении уже знает)."""
    own = i18n.said(e)
    if isinstance(own, i18n.Text):
        return own
    if isinstance(e, json.JSONDecodeError):
        return tr('ошибка в строке {0}, знак {1}').format(e.lineno, e.colno)
    if isinstance(e, UnicodeDecodeError):
        return tr('файл записан не в UTF-8')
    if isinstance(e, ValueError) and 'integer string conversion' in str(e):      # предел Python на длину числа
        return tr('слишком длинное число')
    if what is not None:
        at = place(e)
        i18n.say('%s: %s: %s%s' % (what, type(e).__name__, e, ' (%s)' % at if at else ''))
    if not isinstance(e, OSError):
        return tr('ошибка программы — подробности в журнале программы')
    # пишут сначала в файл «….tmp», и только потом он встаёт на место
    name = next((os.path.basename(x).removesuffix('.tmp') for x in (e.filename2, e.filename) if x and isinstance(x, (str, os.PathLike))), '')
    if e.errno == errno.ENOSPC or getattr(e, 'winerror', None) == 39:        # 39 — тоже «диск заполнен», но Python числит его прочими
        return tr('на диске нет места')
    if name and isinstance(e, PermissionError):
        return tr('нет доступа к «%s» — занято другой программой или не хватает прав') % i18n.Raw(name)
    if name and isinstance(e, FileNotFoundError):
        return tr('нет файла или папки «%s»') % i18n.Raw(name)
    return tr('Windows ответила ошибкой — подробности в журнале программы')
