# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Окно программы для игроков: страницы — в своём окне, а не во вкладке браузера (PoE2Runbook.exe).

Что происходит при запуске:
  * на компьютере работает одна программа: запущена уже — её окно выходит вперёд, вторая не стартует;
  * файлы игрока — в папке данных %APPDATA%\\PoE2 Runbook: планы, герои, архив фильтров, резервные копии, файлы
    планов для обмена (export), настройки (где игра, размер окна) и журнал запуска program.log (журналы пяти
    прежних запусков — program.1.log … program.5.log). Папка самой программы только читается: новая версия ставится
    поверх и ничего из этого не трогает;
  * при первом запуске в пустую библиотеку кладутся планы, пришедшие с программой (как полученные — только для
    просмотра; совпала метка с планом каталога одобренных планов — получают его новые версии);
  * первый запуск новой версии: окно забывает картинки и ролики прежней (drop_cache) — движок держит их сутки, а
    имена файлов у новой версии те же;
  * адрес страниц игрок не видит; порт — постоянный (первый свободный из 4727…4736): настройки страниц
    (язык, свёрнутые блоки) окно хранит по адресу, и они не теряются от запуска к запуску;
  * окно — движок Microsoft Edge WebView2 (он есть в Windows 11, в Windows 10 его ставит Центр обновления); нет
    его — так и сказано, с предложением открыть страницу загрузки Microsoft;
  * поверх окна игры стоят окна программы — список шага, ответ на копию предмета, карточка путевого камня и окно дерева
    (overlay.py): видны, пока под ними видно окно игры; фокус у неё не забирают — кроме набора в поле карточки камня;
    выключаются в «Настройках» («Окна поверх игры»);
  * в заголовке окна — версия программы: «версия игры, под которую она сделана» и номер сборки (appversion.py);
  * о новой версии программа узнаёт сама — с официального адреса, при запуске и раз в 6 часов (update.py; настройка
    «Проверять обновления»); «Обновить» скачивает установщик, сверяет его с подписанным файлом, запускает и закрывает
    программу — установщик дожидается её выхода (мьютекс update.APP_MUTEX) и открывает уже новую; с тем же
    расписанием и под той же настройкой — каталог одобренных планов (plancat.py);
  * закрыли окно — программа закончила работу; в «Редакторе» несохранённые правки — сперва вопрос о них (CloseGuard).

Урон героя считает Path of Building — вторым процессом, чтобы его ошибка или память не задели программу (pobcount.Link): это
тот же exe с первым параметром --damage-count. Он не окно и не сервер — отвечает программе и кончается вместе с ней.

Для проверок: --data <папка> (вместо %APPDATA%\\PoE2 Runbook), --selftest (окно не показывается: страница
загрузилась и сказала статус — код выхода 0); остальные параметры уходят серверу как есть (--log, --clip-file…).
"""
import sys

if __name__ == '__main__' and sys.argv[1:2] == ['--damage-count']:      # до остального: программе здесь делать нечего
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import pobhost
    sys.exit(pobhost.main(sys.argv[2:]))

import argparse
import contextlib
import ctypes
import hashlib
import json
import os
import re
import shutil
import socket
import threading
import time
import traceback
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import appsettings  # noqa: E402
import appversion  # noqa: E402
import datafile  # noqa: E402
import f2log  # noqa: E402
import faults  # noqa: E402
import gamepaths  # noqa: E402
import i18n  # noqa: E402
import keepfile  # noqa: E402
import logtext  # noqa: E402
import planlib  # noqa: E402
import update  # noqa: E402
from i18n import tr  # noqa: E402

APP = 'PoE2 Runbook'
# Заголовок окна программы — «PoE2 Runbook 0.5.5.4» (версия — appversion.py); у прежних сборок — без версии. Окна
# поверх игры называются иначе («PoE2 Runbook · list») и под это правило не подходят.
MAIN_TITLE = re.compile(r'%s( \d[\d.]*)?' % re.escape(APP))
PORTS = range(4727, 4737)
WEBVIEW2 = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'          # номер движка WebView2 у Центра обновления Microsoft
WEBVIEW2_PAGE = 'https://developer.microsoft.com/microsoft-edge/webview2/'
# Пока сервер читает лог (при большом логе — несколько секунд), окно показывает заставку
SPLASH = ('<html><body style="margin:0;background:#15120e;color:#c9b98f;font:600 22px Segoe UI,sans-serif;'
          'display:flex;align-items:center;justify-content:center;height:100vh">' + APP + '</body></html>')
PANE_BLANK = '<html><body style="margin:0;background:#111316"></body></html>'      # окно поверх игры до своей страницы
# Где лежат данные, пришедшие с программой (catalog, knowledge, plans, pob): у собранной программы — её папка
# _internal (sys._MEIPASS), у программы из исходников — папка проекта.
BUNDLE = Path(getattr(sys, '_MEIPASS', HERE.parent))


def data_dir(given=None):
    """Папка данных игрока: --data, иначе %APPDATA%\\PoE2 Runbook (туда, где Windows держит AppData)."""
    if given:
        return Path(given)
    base = gamepaths.known_folder(26) or (Path(os.environ['APPDATA']) if os.environ.get('APPDATA') else Path.home())
    return base / APP


def catalog_dir():
    """Каталог данных игры: у собранной программы — её копия, у исходников — catalog/data проекта."""
    return BUNDLE / 'catalog' / 'data'


def program_version():
    """Версия программы — «версия игры.номер сборки» (appversion.py): версия игры — из каталога данных в программе."""
    try:
        current = (catalog_dir() / 'current.txt').read_text(encoding='utf-8').strip()
    except OSError:
        current = None
    return appversion.program(current) or '%s.%d' % (appversion.GAME, appversion.BUILD)


def seed_plans(data, src=None, template=None, lang='en'):
    """Библиотека пуста (первый запуск) — кладём в неё планы, пришедшие с программой (src — их папка; по умолчанию —
    plans в папке программы). Это планы автора программы, не игрока: они ложатся обычным приёмом плана (planlib.add)
    как полученные — только для просмотра, с пометкой «пришёл с программой» (received.by); свой план на их основе
    игрок делает «Новым планом». Совпала метка с планом каталога одобренных планов — план получает его новые версии
    (plancat.py). Планов с программой нет — свой план из шаблона кампании (template; по умолчанию —
    knowledge/campaign.json программы), как «Новый план» с основой «Шаблон кампании»: маршрут кампании, билд пустой,
    название «Новый план» на языке lang. Без него первый запуск показал бы «Файл плана не найден», а «Новый план»
    есть только в меню героев. Ответ — id добавленных планов."""
    plans = data / 'plans'
    if planlib.scan(plans, busy=True):
        return []
    added = []
    src = Path(src) if src else BUNDLE / 'plans'
    for rec in planlib.scan(src) if src.is_dir() else []:
        try:
            plan = planlib.bundle(src, rec['id'])
            added.append(planlib.add(plans, plan, '', uid=plan['uid'] or None,
                                     extra={'received': {'file': '', 'at': planlib.stamp_text(), 'by': 'program'}}))
        except (OSError, ValueError) as e:
            print('plan %s not added: %s' % (rec['id'], i18n.logged(e)))
    if not added:
        path = Path(template) if template else BUNDLE / 'knowledge' / planlib.TEMPLATE
        try:
            text = datafile.Patient()(path).decode('utf-8-sig')         # сразу после установки его может держать антивирус
            title = str.__str__(i18n.to(tr('Новый план'), lang))
            route_id = json.loads(text).get('id') or 'campaign'
            added.append(planlib.create(plans, title, text, planlib.empty_build(title, route_id),
                                        planlib.TEMPLATE_GROUPS, {'template': 'campaign'}))
        except (OSError, ValueError, AttributeError) as e:
            print('plan from the campaign template not made: %s' % i18n.logged(e))
    return added


def free_port(selftest=False):
    """Первый свободный порт из PORTS; все заняты — любой свободный (настройки страниц тогда начнутся заново). selftest —
    самопроверка сборки (packaging/build.py → --selftest): любой свободный порт вне PORTS — порты установленной программы
    она не занимает (К5, сборка 122)."""
    if selftest:
        for _ in range(20):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                s.bind(('127.0.0.1', 0))
                port = s.getsockname()[1]
            except OSError:
                continue
            finally:
                s.close()
            if port not in PORTS:
                return port
        return 0
    for port in list(PORTS) + [0]:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(('127.0.0.1', port))
            return s.getsockname()[1]
        except OSError:
            continue
        finally:
            s.close()
    return 0


# --- одна программа на компьютере ------------------------------------------------------------------------

_MUTEX = []


def first_instance(data):
    """True — эта программа первая (для этой папки данных); False — такая уже работает."""
    if sys.platform != 'win32':
        return True
    from ctypes import wintypes as w
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateMutexW.argtypes, k.CreateMutexW.restype = [ctypes.c_void_p, w.BOOL, w.LPCWSTR], w.HANDLE
    name = 'Local\\PoE2Runbook-' + hashlib.sha1(os.path.normcase(str(data)).encode('utf-8')).hexdigest()[:12]
    handle = k.CreateMutexW(None, False, name)
    if not handle:
        return True
    _MUTEX.append(handle)               # держим до конца работы программы
    return ctypes.get_last_error() != 183     # ERROR_ALREADY_EXISTS


CACHE_OF = 'windowCache'            # настройки программы: картинки и ролики какой её версии помнит окно


def drop_cache(data, version, tries=5, pause=0.1):
    """Первый запуск новой версии: окно забывает картинки и ролики прежней. Сервер отдаёт их с max-age=86400, кэш окна живёт
    между запусками, а имена файлов от версии к версии те же, — после обновления игрок ещё сутки видел бы прежние.
    Уходит одна папка кэша ответов (Cache); настройки страниц (язык, свёрнутые блоки) лежат рядом, в Local Storage. Чей
    кэш в папке, помнят настройки программы; записи нет — прежней версии, которая её ещё не делала. Папка занята (движок
    прежнего окна ещё не вышел) — всё остаётся как было, следующий запуск попробует снова. Звать до создания окна и только
    первой программе этой папки данных (first_instance). Ответ — False, если окно откроется с прежним кэшем."""
    home, settings = Path(data) / 'webview' / 'EBWebView' / 'Default', Path(data) / 'settings.json'
    cache, gone = home / 'Cache', home / 'Cache.old'
    was = appsettings.load(settings).get(CACHE_OF)
    if was != version:
        if cache.is_dir():
            shutil.rmtree(gone, ignore_errors=True)
            for left in reversed(range(tries)):
                try:
                    cache.rename(gone)          # целиком или никак: половину папки движок принял бы за испорченную
                    break
                except OSError as e:
                    if not left or gone.exists():
                        print('window cache: busy, kept until the next start (%s)' % e)
                        return False
                    time.sleep(pause)
            print('window cache: pictures and clips of %s forgotten' % (was or 'an earlier version'))
        appsettings.update(settings, **{CACHE_OF: version})
    if gone.is_dir():                           # и то, что не успел стереть прошлый запуск; окно этого не ждёт
        threading.Thread(target=shutil.rmtree, args=(gone, True), daemon=True).start()
    return True


def lift(hwnd):
    """Окно — вперёд (и из свёрнутого)."""
    from ctypes import wintypes as w
    u = ctypes.WinDLL('user32', use_last_error=True)
    u.ShowWindow.argtypes, u.SetForegroundWindow.argtypes = [w.HWND, ctypes.c_int], [w.HWND]
    u.IsIconic.argtypes = [w.HWND]
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)          # SW_RESTORE: каким было — обычным или на весь экран
    u.SetForegroundWindow(hwnd)


def bring_front():
    """Окно уже работающей программы — вперёд (и из свёрнутого)."""
    if sys.platform != 'win32':
        return
    from ctypes import wintypes as w
    u = ctypes.WinDLL('user32', use_last_error=True)
    u.FindWindowExW.argtypes, u.FindWindowExW.restype = [w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR], w.HWND
    u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    wins = gamepaths.windows()
    me = os.path.normcase(os.path.abspath(sys.executable))
    hwnd, title = None, ctypes.create_unicode_buffer(128)
    for _ in range(4096):                      # все окна верхнего уровня: в заголовке окна программы — её версия
        hwnd = u.FindWindowExW(None, hwnd, None, None)
        if not hwnd:
            return
        u.GetWindowTextW(hwnd, title, 128)
        if not MAIN_TITLE.fullmatch(title.value):
            continue
        exe = wins.exe(hwnd) if wins else None
        if exe and os.path.normcase(os.path.abspath(exe)) == me:      # не окно проводника с тем же названием
            lift(hwnd)
            return


# --- закрытие окна ------------------------------------------------------------------------------------------

class CloseGuard:
    """Закрывают окно, а в «Редакторе» несохранённые правки. Крестик, Alt+F4 и «Закрыть окно» на панели задач закрывают окно мимо
    страницы: вопрос браузера о правках (beforeunload) не звучит, и до сборки 52 они пропадали молча. Теперь окно с
    «Редактором» сперва спрашивает страницу (closeGuard в admin.html). Терять нечего — закрывается сразу. Есть что —
    страница задаёт тот же вопрос, что при уходе в «Игру», а окно ждёт ответа. Страница зависла — закрывается, как раньше.
    Windows выключается или установщик просит освободить файлы — закрывается без вопроса: их держать нельзя.
    То же перед обновлением (free): установщик запускают, когда программу уже можно закрыть."""

    WAIT = 3            # сколько секунд ждать одного ответа страницы
    SILENT = 6, 30      # сколько секунд она молчит, если зависла: ещё не спрошена · вопрос уже на экране

    def __init__(self, win):
        self.win = win
        self.sure = False                   # закрытие решено — больше не спрашивать
        self.lock = threading.Lock()        # вопрос — один: крестика или обновления
        self.asks = self.stays = 0          # вопросов задано; сколько раз крестику ответили «остаться»

    def attach(self):
        """До показа окна: слушать его закрытие. Событие самой Windows Forms — в нём есть и причина закрытия."""
        self.win.native.FormClosing += self.on_closing

    def on_closing(self, _, args):
        """Окно закрывают. Ответа страницы здесь не ждут — это поток самого окна, и он нужен ей для ответа: закрытие
        отменяется, а закроет окно cross, когда можно."""
        try:
            if self.sure or str(args.CloseReason) == 'WindowsShutDown' or not self.editor():
                return
            args.Cancel = True
        except Exception:
            traceback.print_exc()           # спросить не вышло — окно закрывается, как раньше
            return
        threading.Thread(target=self.cross, daemon=True).start()

    def editor(self):
        """В окне — «Редактор»: несохранённые правки бывают только там."""
        return urlsplit(str(self.win.native.browser.url or '')).path == '/admin'

    def page(self, code):
        """Ответ страницы на code; None — не ответила: занята, сменяется, зависла, или окна уже нет."""
        said = []

        def call():
            try:
                said.append(self.win.evaluate_js(code))
            except Exception as e:
                print('close: the page gave no answer: %s' % e)
        t = threading.Thread(target=call, daemon=True)
        t.start()
        t.join(self.WAIT)
        return said[0] if said else None

    def ask(self, update=False):
        """Можно ли закрывать: True — терять нечего или о правках решили; False — остаются (так ответили или запись не прошла);
        None — страница молчит. Пока вопрос на экране, ждёт. Закрывают сами — вопрос показать: свёрнутое окно закрывают и с
        панели задач. Закрывает обновление (update) — страница, когда можно, уходит в «Игру»: терять там нечего."""
        self.asks += 1
        question = 'window.closeGuard ? closeGuard(%d, %d) : "go"' % (self.asks, update)
        code = '"here"'                     # сперва — отвечает ли она вообще: вопрос, дошедший до неё потом, никто бы не слушал
        shown, silent, waits = update, 0, 0
        while self.editor():
            start = time.monotonic()
            said = self.page(code)
            if said in ('go', 'stay'):
                return said == 'go'
            if said == 'here':
                code, silent = question, 0
                continue
            if said == 'wait':
                silent, waits = 0, waits + 1
                if not shown:
                    shown = True
                    self.show()
            time.sleep(0.15 if waits < 200 else 0.5)
            if said != 'wait':              # молчит или ещё открывается (тогда «не ответила» приходит сразу)
                silent += min(time.monotonic() - start, self.WAIT)      # компьютер спал — это не молчание
                if silent >= self.SILENT[waits > 0]:
                    return None
        return True

    def show(self):
        try:
            lift(self.win.native.Handle.ToInt32())
        except Exception:
            traceback.print_exc()

    def cross(self):
        """Окно хотели закрыть: закрыть его, когда можно. Страница зависла — закрывается, как раньше."""
        if not self.lock.acquire(blocking=False):
            return self.show()              # вопрос уже на экране
        sure = True
        try:
            sure = self.ask() is not False
        except Exception:
            traceback.print_exc()
        finally:
            if sure:
                self.sure = True            # только «решено»: решение закрыть, принятое обновлением, «остаться» не отменяет
            else:
                self.stays += 1
            self.lock.release()
        if sure:
            self.win.destroy()

    def free(self):
        """Программу закроет обновление (update.Updater): можно ли сейчас. Остались (хотя бы крестику, пока его вопрос был на
        экране), окно уже закрывают или страница молчит (открыто окно «Сохранить как») — нельзя: обновление отложено. Вперёд
        окно не выходит — под ним может быть игра."""
        stays = self.stays
        with self.lock:
            return not self.sure and self.stays == stays and self.ask(update=True) is True


# --- язык сообщений и окна Windows -------------------------------------------------------------------------

WIN_LANGS = {0x19: 'ru', 0x09: 'en', 0x07: 'de', 0x0C: 'fr', 0x0A: 'es', 0x16: 'pt', 0x11: 'ja', 0x12: 'ko', 0x1E: 'th',
             0x1F: 'tr'}


def message_lang():
    """Язык сообщений окна: язык клиента игры из её настроек, иначе язык Windows, иначе английский."""
    try:
        with open(gamepaths.config_in(gamepaths.game_docs()), encoding='utf-8-sig', errors='replace') as f:
            for line in f:
                if line.startswith('language='):
                    code = logtext.CONFIG_LANGS.get(line.split('=', 1)[1].strip().lower())
                    if code:
                        return i18n.pick(code)
    except OSError:
        pass
    try:
        code = WIN_LANGS.get(ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF)
    except (OSError, AttributeError):
        code = None
    return i18n.pick(code or 'en')


def ask(text, yes_no=False):
    """Окно сообщения Windows; True — нажали «Да»."""
    flags = 0x04 | 0x30 if yes_no else 0x10          # MB_YESNO + MB_ICONWARNING / MB_ICONERROR
    try:
        return ctypes.windll.user32.MessageBoxW(None, str(text), APP, flags) == 6
    except (OSError, AttributeError):
        return False


def webview2():
    """Версия движка WebView2 на этом компьютере (так её узнаёт сама Microsoft); None — его нет."""
    reg = gamepaths.registry()
    if not reg:
        return None
    for root, key in (('HKLM', 'SOFTWARE\\WOW6432Node\\Microsoft\\EdgeUpdate\\Clients\\' + WEBVIEW2),
                      ('HKLM', 'SOFTWARE\\Microsoft\\EdgeUpdate\\Clients\\' + WEBVIEW2),
                      ('HKCU', 'Software\\Microsoft\\EdgeUpdate\\Clients\\' + WEBVIEW2)):
        v = reg.value(root, key, 'pv')
        if v and v != '0.0.0.0':
            return v
    return None


def on_screen(geo):
    """Место окна из настроек — только если оно на одном из нынешних мониторов (монитор могли отключить)."""
    try:
        m = ctypes.windll.user32.GetSystemMetrics
        left, top, width, height = m(76), m(77), m(78), m(79)
    except (OSError, AttributeError):
        return False
    x, y = geo.get('x'), geo.get('y')
    return isinstance(x, int) and isinstance(y, int) and left <= x < left + width - 100 and top <= y < top + height - 100


# --- журнал программы ---------------------------------------------------------------------------------------

LOG_NAME = 'program.log'
LOGS_KEPT = 5               # журналов прежних запусков рядом: program.1.log (предыдущий) … program.5.log


class Stamped:
    """Журнал программы: в начале каждой строки — день и время. По ним строку журнала сопоставляют с тем, что игрок
    видел на экране (снимок экрана, «около трёх часов дня»). Пустые строки остаются пустыми. Не пишется сам журнал (на диске
    нет места) — программа работает дальше: строку пишут и посреди отказа, до того как вернуть на место прежний план."""

    def __init__(self, file):
        self.file, self.fresh, self.lock = file, True, threading.Lock()
        self.encoding = file.encoding

    def write(self, text):
        if not text:
            return 0
        with self.lock:
            out = []
            for i, part in enumerate(text.split('\n')):
                if i:
                    out.append('\n')
                    self.fresh = True
                if part:
                    if self.fresh:
                        out.append(time.strftime('%m-%d %H:%M:%S  '))
                        self.fresh = False
                    out.append(part)
            with contextlib.suppress(OSError):
                self.file.write(''.join(out))
        return len(text)

    def flush(self):
        with contextlib.suppress(OSError):
            self.file.flush()

    def fileno(self):
        return self.file.fileno()

    def isatty(self):
        return False


def open_log(data):
    """Журнал этого запуска — <папка данных>/program.log, новый на каждый запуск. Журналы прежних запусков не
    стираются: прежний program.log становится program.1.log, тот — program.2.log, и так до LOGS_KEPT; самый старый
    уходит. Файл, который не переименовался (открыт в другой программе), остаётся как есть."""
    data = Path(data)
    for n in range(LOGS_KEPT, 0, -1):
        old = data / ('program.%d.log' % (n - 1)) if n > 1 else data / LOG_NAME
        try:
            if old.is_file():
                os.replace(old, data / ('program.%d.log' % n))
        except OSError:
            pass
    return Stamped(open(data / LOG_NAME, 'w', encoding='utf-8', errors='replace', buffering=1))


def about_check(url):
    """Проверка сборки: окну «О программе» есть что показать — в папке программы лежат LICENSE, NOTICE.md и
    THIRD-PARTY.md, а список сторонних компонентов собран (их кладёт packaging/build.py). Ответ — что не так ('' — всё
    на месте); сказанное попадает в журнал."""
    import json
    import urllib.request
    try:
        with urllib.request.urlopen(url.rstrip('/') + '/api/about', timeout=20) as r:
            got = json.loads(r.read().decode('utf-8'))
    except Exception as e:      # noqa: BLE001 — любой отказ — это провал проверки
        problem = 'no answer: %s' % e
    else:
        import about
        missing = [n for n in about.LEGAL if n not in (got.get('files') or [])]
        count = len(got.get('components') or [])
        problem = ('missing files: %s' % ', '.join(missing)) if missing else '' if count else 'no third-party list'
        print('SELFTEST about: version %s, files %s, components %d' % (got.get('version'), ', '.join(got.get('files') or []),
                                                                       count))
    if problem:
        print('SELFTEST about: %s' % problem)
    return problem


def plan_check(app):
    """Проверка сборки: программа прочла план — из комплекта или свой из шаблона кампании (seed_plans). Нет плана —
    первый запуск игрока начнётся с «Файл плана не найден»: такая сборка не годится. Ответ — что не так ('' — план
    есть); сказанное попадает в журнал."""
    try:
        lib = app.library()
    except Exception as e:      # noqa: BLE001 — любой отказ — это провал проверки
        lib, error = [], 'plan library: %s' % e
    else:
        error = ('plan not loaded: %s' % app.plan_error) if app.plan_error else '' if lib else 'empty plan library'
    print('SELFTEST plan: %s' % (error or '%s (plans in library: %d)' % (app.plan_path, len(lib))))
    return error


# --- запуск -------------------------------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument('--data')
    ap.add_argument('--selftest', action='store_true')
    own, rest = ap.parse_known_args(argv)
    data = data_dir(own.data)
    data.mkdir(parents=True, exist_ok=True)
    if not first_instance(data):
        bring_front()
        return 0
    # отметка для установщика новой версии: он ждёт, пока её нет (программа закрылась), — packaging/update.iss
    _MUTEX.append(update.hold_app_mutex())

    # Журнал запуска: что нашла программа, что не так. У окна программы нет консоли — пишем в файл. Журналы прежних
    # запусков остаются рядом (open_log): программу закрыли или она упала, запустили заново — что было, читается.
    log = open_log(data)
    sys.stdout = sys.stderr = log
    version = program_version()
    print('%s %s · Python %s · %s' % (APP, version, sys.version.split()[0], time.strftime('%Y-%m-%d %H:%M:%S')))
    print('update key: %s' % update.key_name())     # ключ подписи обновлений в этой сборке (отпечаток) или none
    i18n.CONSOLE[0] = 'en'
    lang = message_lang()

    if sys.platform == 'win32' and not webview2():
        print('WebView2: not found')
        text = tr('Для окна программы нужен движок Microsoft Edge WebView2 — его нет на этом компьютере. Открыть страницу загрузки Microsoft?')
        if not own.selftest and ask(i18n.to(text, lang), yes_no=True):
            webbrowser.open(WEBVIEW2_PAGE)
        return 3

    import webview      # pywebview: окно с движком WebView2
    import server       # noqa: E402 — сервер страниц; его модули рядом

    added = seed_plans(data, lang=lang)
    if added:
        print('plans added: %s' % ', '.join(added))
    port = free_port(own.selftest)
    args = ['--port', str(port), '--plans', str(data / 'plans'), '--runs', str(data / 'runs'),
            '--archive', str(data / 'filters'), '--settings', str(data / 'settings.json'),
            '--catalog', str(catalog_dir()), '--knowledge', str(BUNDLE / 'knowledge'), '--count', str(BUNDLE / 'pob')] + rest

    try:
        drop_cache(data, version)
    except Exception:
        traceback.print_exc()               # с прежним кэшем программа работает как раньше
    settings = appsettings.load(data / 'settings.json')
    geo = settings.get('window') if isinstance(settings.get('window'), dict) else {}
    size = {'width': geo['w'], 'height': geo['h']} if isinstance(geo.get('w'), int) and isinstance(geo.get('h'), int) \
        and geo['w'] >= 640 and geo['h'] >= 480 else {'width': 1440, 'height': 920}
    place = {'x': geo['x'], 'y': geo['y']} if on_screen(geo) else {}
    win = webview.create_window('%s %s' % (APP, version), html=SPLASH, min_size=(760, 520), background_color='#15120e',
                                hidden=own.selftest, text_select=True, **size, **place)
    guard = CloseGuard(win)
    dialog = getattr(getattr(webview, 'FileDialog', None), 'FOLDER', None) or getattr(webview, 'FOLDER_DIALOG', 20)
    result = {'code': 0, 'update': False}

    # Окна поверх игры (overlay.py): список шага, ответ на копию, карточка путевого камня, дерево и счётчик опыта. Создаются
    # скрытыми вместе
    # с окном программы, за краем экрана; свои свойства и место получают от overlay.Overlay (start_overlay), страницы — когда
    # готов сервер (boot).
    panes, over = {}, []
    if sys.platform == 'win32':
        try:
            import overlay
            bridge = overlay.Bridge()
            for part in ('list', 'answer', 'way', 'tree', 'xp'):
                wide, tall = overlay.SIZE[part]
                # text_select=True: запрет выделения текста — правило самой страницы (html.ov body); свой <style>,
                # который pywebview вставил бы для этого, Content-Security-Policy страницы не пускает
                panes[part] = webview.create_window('%s · %s' % (APP, part), html=PANE_BLANK, js_api=bridge, width=wide,
                                                    height=tall, x=-20000, y=-20000, hidden=True, frameless=True,
                                                    easy_drag=False, shadow=False, focus=False, on_top=True,
                                                    resizable=False, min_size=(60, 20), background_color='#111316',
                                                    text_select=True)
        except Exception:
            traceback.print_exc()
            panes = {}

    def main_window():
        try:
            return win.native.Handle.ToInt32()
        except Exception:
            return None

    def start_overlay(app):
        """Окна поверх игры — в работу. До server.serve(): клавишу «Программа ↔ игра» он берёт из app при старте."""
        wins = gamepaths.windows()

        def game_front():
            src = app.clip_source           # тот же ответ «впереди ли игра», что у буфера обмена и клавиш
            return bool(src is not None and hasattr(src, 'game_in_front') and src.game_in_front())
        # герой в игре — по логу: тот же признак, по которому программа останавливает время («вне игры»)
        o = overlay.Overlay(app, game_front, find_game=wins.game_window if wins else None, api=bridge,
                            playing=lambda: bool(app.parser.in_game))
        for part, pane in panes.items():
            o.add(part, pane)
        over.append(o)
        app.overlay = dict(server.overlay_from(settings), can=True)
        app.window_toggle = lambda: o.switch(main_window())
        app.window_front = lambda: o.win.foreground() == main_window()
        app.press_hook = o.press            # ответ на ввод на месте: «СЧИТАЮ» и нажатая кнопка — в миг F2
        threading.Thread(target=o.run, daemon=True).start()

    def after_close():
        """Окно программы закрыли — закрыть и окна поверх игры: пока открыто хоть одно окно, программа не завершается.
        Не завершилась сама за несколько секунд — завершаем: без окна программа работать не должна (вторую не запустить)."""
        for o in over:
            o.stop = True
        for _ in range(3):
            for pane in panes.values():
                try:
                    pane.destroy()
                except Exception:
                    pass
            time.sleep(0.5)
        time.sleep(0 if result['update'] else 3)      # установщик новой версии ждёт выхода программы
        print('closed by watchdog, code %d' % result['code'])
        log.flush()
        leave(result['code'])

    def pick_folder():
        """Окно выбора папки игры (кнопка «указать папку игры» на странице)."""
        start = os.environ.get('ProgramFiles(x86)') or ''
        got = win.create_file_dialog(dialog, directory=start)
        return got[0] if got else None

    def remember_window():
        try:
            appsettings.update(data / 'settings.json', window={'w': int(win.width), 'h': int(win.height),
                                                               'x': int(win.x), 'y': int(win.y)})
        except Exception:
            pass

    def quit_for_update():
        """Установщик новой версии запущен: окно запоминает своё место и закрывается, программа завершается —
        установщик ждёт её выхода, ставит новую версию и открывает её. Не завершилась за 10 секунд — завершаем."""
        result['update'] = guard.sure = True
        remember_window()
        threading.Timer(10, leave, (0,)).start()
        try:
            win.destroy()
        except Exception:
            traceback.print_exc()
            leave(0)

    def start_updates(app):
        """Обновление программы (update.py): проверка при запуске и раз в 6 часов (чаще, пока игра новее программы),
        «Обновить» на страницах. Только у собранной программы: из исходников обновлять нечего."""
        upd = update.Updater(version, data / 'update', data / 'settings.json', update.embedded_key(), quit=quit_for_update,
                             # версия каталога — какая сейчас: при запуске его файл могла держать другая программа
                             urgent=lambda: appversion.newer(app.game_tag, (app.base_catalog or {}).get('version')), free=guard.free)
        upd.changed = app._bump
        upd.also.append(app.plancat_check)          # каталог одобренных планов — с тем же расписанием и настройкой
        app.updater = upd
        upd.start()

    def boot():
        try:
            ready = server.prepare(args)
            if ready is None:
                raise RuntimeError(tr('порт %d занят другой программой') % port)
            app = ready[0]
            app.picker = pick_folder
            app.journal = data / LOG_NAME
            app.f2 = f2log.Journal(data)
            if getattr(sys, 'frozen', False) and not own.selftest:
                try:
                    start_updates(app)
                except Exception:
                    traceback.print_exc()       # без проверки обновлений программа работает как раньше
            if panes:
                try:
                    start_overlay(app)
                except Exception:
                    traceback.print_exc()       # без окон поверх игры программа работает как раньше
            threading.Thread(target=server.serve, args=ready, daemon=True).start()
            win.load_url(ready[2])
            if over:
                for part, pane in panes.items():
                    pane.load_url(ready[2] + '?ov=' + part)
        except Exception as e:
            traceback.print_exc()
            result['code'] = 1
            if not own.selftest:
                ask(i18n.to(tr('Программа не запустилась: %s') % faults.why(e, None), lang))
            win.destroy()
            return
        if own.selftest:
            # проверка сборки: страница загрузилась, её код отработал и показал строку состояния
            status = None
            for _ in range(240):
                time.sleep(0.5)
                try:
                    status = win.evaluate_js("(function(){var s=document.querySelector('.status');"
                                             "return s?s.textContent:''})()")
                except Exception:
                    status = None
                if status:
                    break
            print('SELFTEST status: %r' % (status,))
            legal = about_check(ready[2]) if getattr(sys, 'frozen', False) else ''
            with app.cond:
                planned = plan_check(app)
            result['code'] = 0 if status and not legal and not planned else 2
            win.destroy()

    if not own.selftest:
        win.events.closing += remember_window
        win.events.before_show += guard.attach
    win.events.closed += after_close
    webview.settings['ALLOW_DOWNLOADS'] = True             # «Скачать файл плана» — в папку «Загрузки»
    webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER'] = True
    webview.start(boot, gui='edgechromium', private_mode=False, storage_path=str(data / 'webview'))
    print('closed, code %d' % result['code'])
    log.flush()
    return result['code']


def leave(code):
    """Завершает программу. Фоновые потоки сервера не ждём: всё нужное записано по ходу работы. Кроме копий слов игрока — их пишет свой поток
    (keepfile.Copies), а последние слова, место окна, сказаны только что."""
    keepfile.copies.flush(2)
    os._exit(code)


if __name__ == '__main__':
    leave(main())
