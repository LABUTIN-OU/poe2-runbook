# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Петли ударов боссов из файлов установленной игры — набор для показа в программе и на страницах боссов сайта;
инструмент сборки каталога (только машина автора: программа и сайт ничего не рисуют, они показывают готовые ролики).

Слова автора 2026-12-19: «можно ли эти анимации понять к каким ударам относятся чтобы автоматизировать создание
презентации удара?»; 2026-12-20: «если мы сохраним в проекте все наработки при обновлениях, сможем перегенерировать
измененные части». Вид петли — принятый автором прогон пробы work/bestiary/hit-clips-probe/out-v3 («Узнаётся», «По
всем ударам», «Пол, камера за боссом»); устройство — work/bestiary/TASK-hit-clips-system-2026-12-20.md, формат набора —
договор work/bestiary/boss-clips/CONTRACT.md (формат 1).

Что получается — набор work/bestiary/boss-clips/<версия игры>/:
- bundles.json — связки всех страниц боссов сайта: страницы с одной моделью тела (AOFiles[0] монстров их ударов) и
  одним видом. Вид считается из того, из чего рисуется модель (как у картинок боссов): .ao с тем, что он наследует и
  навешивает, сетки и их материалы с цветными текстурами, броня и оружие разновидности, части, которые не рисуются
  (.ao прячет, сценарий .ot не показывает), масштаб (ModelSizeMultiplier) и стойка в бою (Idle общего блока файла
  действий). Удары связку не делят: её удары — объединение ударов страниц;
- <связка>/<стойка>-<анимация>.av1.mp4 и .h264.mp4 — петля удара в стойке (480 × 480, 30 к/с, рамка программы
  впечатана), still-<петля>.webp — кадр удара без своего движения; index.json — только у связки, которую автор принял
  (accepted её правила); manifest.json — камера связки и отпечатки файлов игры каждой петли (для пересборки), и с босса какой
  страницы снято (lead), если это уже не первая: новая страница в связке принятого не меняет.

Правило связки — catalog/clips-rules/<связка>.json — только то, чего нет в файлах: стойки по порядку показа (ключ,
слово в Id части с большой буквы, блок stance файла действий, состояние сценария .ot, в котором игра навешивает вещи
этой стойки, имена на 10 языках программы), ручные поправки (fixes) и accepted. Нет правила — одна стойка, петли
снимаются для листа, index.json не пишется.

Удар помощника. Сцена боя ставит у арены отдельных монстров, и часть ударов босса наносят они: хвост Пожирателя, муж
вдовы. В расчёте у такого удара есть scene — {умение: Id помощника}; его части без scene — приёмы босса, которые
помощника только зовут. Помощника называет поле правила helpers: {<короткое имя>: {monster: <Id>, …поля правила связки}}:
своё тело, свой файл действий, свои эффекты, рост и папка работы (<связка>/<помощник>); набор, index.json и manifest.json
у связки общие. Ролики — <помощник>-<анимация>, в index.json они под единственной безымянной стойкой босса, а у босса с
именами стоек имя на 10 языках нужно и помощнику. Удар помощника без своего тела (взрыв, снаряд) можно показать и приёмом
самого босса — тогда его ключ стоит в hits самой связки. Правило не сказало ни того, ни другого — отказ всей связке: чужое
движение под этим ударом хуже никакого.

Порядок на связку:
1. Удары её страниц (расчёт сайта calc-<версия>.json) — объединение: ключ, который есть на нескольких страницах, там
   значит одно и то же — те же части (pieces) и тот же разбор (ниже); у каждой страницы удары одного монстра — иначе
   связки в наборе нет, причина — в отчёте.
2. Удар → его части (GrantedEffects) → действие (Animation.Id) → строка файла действий (.act). Стойка — по слову
   правила в Id части; нет строки в её блоке — общий блок (вещи стойки остаются); у части без слова действие только
   в одном блоке stance — этот блок и его стойка; @Другое — ссылка; ChargeStart — цепочкой ChargeStart → Charge ×3 →
   ChargeEnd. Удар, у которого ни одна часть не двигает тело, — «без своего движения»: по названию (слова Id его частей
   в имени анимации или в событиях петли ровно одного другого удара) — часть того удара, иначе приём выбирает сервер.
3. Петля: модель и материалы — catalog/boss_model.Reader (правила картинок боссов), ключи анимации — плавно (между
   ключами линейно, повороты нормированно); вещи стойки — AddAttached её состояния из .ot разновидности; события
   анимаций тела (.ao): попадания (contact, smash, geotrigger*, hit_ground; ближе 0,15 с — одно), метка «нельзя
   заблокировать» (unblockable.epk), следы взмахов (TrailsEffects по группам костей, кусок живёт 0,1 с), перемещение
   (MoveEventType). Разбег — бег файла действий × (1 + base_movement_velocity_+% частей ударов связки), удар на обычном ходу
   (Run) — просто бег; наскок —
   1,5 роста общей стойки между leave_ground и hit_ground (дальности в файлах нет — условно).
4. Камера — одна на связку: держит 97 % кадров всех ударов всех стоек (образец — каждый 3-й кадр каждой петли без
   перемещения, каждая 6-я вершина); снимок — Blender (catalog/boss_clips_blend.py) по 60 кадров, перед каждым
   запуском — идёт ли игра: идёт — 2 потока, нет — 12. Ролики — ffmpeg: AV1 и H.264 (настройки — AV1, AV1_MORE, H264),
   фон рамки впечатан, как его рисует браузер.
5. Проверки (правила, не имена) — петли нет, причина в отчёте и в manifest.json: анимации нет в скелете или поза не
   прочиталась, часть модели не собралась или встала в стороне от тела, вершины улетели, части меняются по ходу петли,
   фигура пустая или тёмная, петля короче 0,3 с. Лучше без петли, чем неверная; удар, у которого не осталось ни одной
   петли, снимает index.json связки.
6. Пересборка: отпечаток петли — её разбор (цепочка анимаций, стойка, вещи, скорости, вид) и прочитанные ею файлы
   игры (у скелета — кости и её анимации, у .ao — он без событий и события её анимаций, остальные — целиком). Совпал с
   manifest.json набора (или прежней версии игры — тогда ролики берутся оттуда) — петля не переснимается. Иначе
   выгружаются все петли связки (образец камеры); камера сдвинулась больше чем на 0,5 % — переснимаются все, нет —
   только изменённые. Заменённые ролики остаются в рабочей папке (was/) — для листа «было / стало».

    python -X utf8 catalog/boss_clips.py                          # bundles.json и все связки с правилами
    python -X utf8 catalog/boss_clips.py --bundle crowbell --sheet <папка листа> [--was <набор «было»>]
--set — корень наборов (по умолчанию work/bestiary/boss-clips), --dry — только сказать, что будет переснято,
--force — переснять всё, --bundles-only — только bundles.json, --work / --keep — рабочая папка (по умолчанию во
временной, удаляется без --keep), --calc, --dat, --game, --oodle, --blender — как у boss_pics.py. Пока идёт игра —
один такой процесс."""
import argparse
import contextlib
import copy
import ctypes
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent            # catalog/
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import boss_coat  # noqa: E402
import boss_model  # noqa: E402
import boss_pics  # noqa: E402
import boss_sway  # noqa: E402
import game_files  # noqa: E402

Refused = boss_model.Refused
FORMAT = 1                  # формат index.json (договор)
RECIPE = 2                  # вид петли; другой номер — каждая петля переснимается. 1 — прогон пробы out-v3; 2 — в
                            # ролике каждый снятый кадр (на 1 каждый шестой повторялся), 64 пробы на точку
FPS = 30                    # кадров в секунду: ключи анимаций игры — номера кадров при 30 к/с
SIDE = 480                  # сторона ролика
PITCH, YAW = 40.0, 200.0    # камера: наклон сверху и поворот, градусы
LIGHT = boss_pics.LIGHT     # свет ярче пробы картинок во столько раз
OPTIONS = ('floor', 'follow')   # пол с сеткой; камера едет за перемещением
CHUNK = 60                  # кадров на один запуск Blender: между запусками — проверка, идёт ли игра
THREADS_GAME, THREADS_FREE = 2, 12      # потоки Blender: игра идёт — 2, не идёт — 12 (из 32)
FFMPEG_GAME, FFMPEG_FREE = 2, 8         # потоки ffmpeg
FX_GB = 3                   # столько памяти держит процесс, который рисует эффекты: таблицы игры, картинки петли, кадр
SPARE_GAME, SPARE_FREE = 20, 6          # столько ГБ остаётся игре и другим программам
CHARGE_LOOPS = 3            # разбег: столько пробежек между началом и концом
LEAP_SHARE = 1.5            # наскок: дальность — столько ростов общей стойки (условно: в игре — до игрока)
TRAIL_SEG = 0.1             # сколько живёт кусок следа, с (segment_duration слоя дуги в .trl игры)
TRAIL_SUB = 8               # выборок следа на кадр
TRAIL_ACROSS = 7            # точек поперёк ленты (между костями группы — по ломаной)
TRAIL_FINE = 25             # … у следа с текстурой игры: по столбцам её рисунка
TRAIL_ALPHA = ([0.0, 0.143, 0.286, 0.429, 0.571, 0.714, 1.0], [0.18, 1.0, 0.42, 0.23, 0.16, 0.1, 0.0])  # color_a дуги
HIT_NAMES = ('contact', 'smash', 'hit_ground')  # события попадания (и всё, что начинается с geotrigger)
HIT_MERGE = 0.15            # попадания ближе — одно, с
WINDOW = 0.1                # попадание удара в упор — середина его окна урона, но не позже стольких секунд от начала
UNDER = '_under'            # звено цепочки правила: тело уходит под пол и едет под ним
SINK, HIDE = 0.3, 0.5       # … столько секунд уходит и столько его не видно
CLOSE = 10                  # отрезок правила замыкается в петлю: столько последних кадров поза переходит в начало
AFTER = 100000.0            # время ключей этого перехода в дорожках анимации (после всех её кадров)
LAYER = 1.4                 # добавочный слой движения: во столько раз его круг быстрее или медленнее своего, чтобы в петле их было целое число
SUNK = 0.05                 # общая стойка ниже пола больше чем на такую долю роста — босс стоит в земле
DIVE = 0.25                 # … или петля уходит под пол глубже такой доли роста — ныряет
GROUND = 1                  # как снято то, что под полом (его не видно); другой номер — такие петли переснимаются
MIN_LEN = 0.3               # петля короче — не петля, с
REF_STEP, REF_VERTS = 3, 6  # образец камеры: каждый 3-й кадр петли, каждая 6-я вершина
REF_SEEN = 40               # … у петли с полом кадр в счёт, когда над полом столько её вершин
HALF = math.tan(math.atan(18.0 / 50.0))     # полуширина кадра на единицу глубины (объектив 50 мм, кадр 36 мм)
X_IN, Y_TOP, Y_BOT = 0.92, 0.94, 0.94       # поля кадра: доля полукадра по сторонам, сверху, снизу
CLIMB_TOP, CLIMB_SECONDS = 0.97, 0.5       # камера поднимается за взлетевшим телом: верх его остаётся на этой доле полукадра, подъём и возврат — за столько (climb_of)
FADE_IN, IN_LIGHT = 0.85, 0.7               # пятно пола: полуширина в полукадрах (та же, что в boss_clips_blend.py); дальше этой её доли от цели босс — в темноте
SHARE = 97                  # камера держит столько процентов кадров всех ударов (вершина наскока может коснуться края)
CAMERA_TOL = 0.005          # камера связки сдвинулась меньше чем на столько от размера кадра — прежняя
DARK = boss_pics.DARK       # средняя яркость фигуры ниже — «тёмная» (как у картинок боссов)
BG = (0x1b, 0x1e, 0x21)     # рамка программы: #15181c + белый 6/255 (её .bz-shot над разделом)
GLOW = ((127, 178, 255), 0.07, 0.8)     # radial-gradient(closest-side, rgba(127,178,255,.07), transparent 80%)
LANGS = ('ru', 'en', 'de', 'es', 'fr', 'pt', 'ja', 'ko', 'th', 'tr')     # языки программы (имена стоек)
SECTIONS = ['act1', 'act2', 'act3', 'act4', 'interlude', 'act5', 'act6', 'maps', 'pinnacle']   # порядок страниц связки
GENERIC_WORDS = {'ga', 'gs', 'eaa', 'trigger', 'tc', 'dtt', 'melee'}    # слова Id частей, которые ничего не называют
SKIP_EVENT_TYPES = ('SoundEventType', 'HapticEventType', 'FadeFloat', 'TimelineParameterEventType', 'PoiseEventType')
AV1 = ['-c:v', 'libsvtav1', '-preset', '2', '-crf', '24', '-g', '300']
AV1_MORE = 'enable-variance-boost=1:tune=0'      # иначе сжатие замыливает то, из чего состоят эффекты: брызги, лучи, пыль на тёмном
H264 = ['-c:v', 'libx264', '-preset', 'veryslow', '-tune', 'film', '-crf', '18']
# цвета названы в самом ролике: без этого браузер читает AV1 по другой таблице, чем он записан, и красное светлеет
# Оси игры левые: z вниз, а правая рука модели лицом к −y — со стороны −x. Blender и эффекты считают в правых, поэтому всё в папке
# работы (кадры тела, кадры с эффектами, check-*.png) — зеркальное; лицом его поворачивает сжатие. С записью боя сверять ролик
MIRROR = 'hflip'
COLOR = (MIRROR + ',scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,'
         'setparams=colorspace=bt709:color_primaries=bt709:color_trc=iec61966-2-1:range=tv')
CODING = {'av1': ' '.join(AV1[1:] + [AV1_MORE]), 'h264': ' '.join(H264[1:]), 'color': COLOR}      # в manifest.json: сжато иначе — ролики заново
FILES = {'av1': '{file}.av1.mp4', 'h264': '{file}.h264.mp4'}
RULES = HERE / 'clips-rules'
SET_ROOT = ROOT / 'work' / 'bestiary' / 'boss-clips'


# ---------- мелочи

def sha(data):
    return hashlib.sha256(data if isinstance(data, (bytes, bytearray, memoryview)) else data.encode('utf-8')).hexdigest()


def canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str)


def write_json(path, obj):
    """JSON с отступом 1, концы строк LF (как у набора образца)."""
    Path(path).write_bytes((json.dumps(obj, ensure_ascii=False, indent=1) + '\n').encode('utf-8'))


def version_key(v):
    return tuple(int(x) for x in re.findall(r'\d+', v))


def game_running():
    """Идёт ли игра (процесс PathOfExile…): тогда Blender и ffmpeg берут меньше потоков."""
    r = subprocess.run(['tasklist', '/fo', 'csv', '/nh'], capture_output=True, text=True, errors='replace')
    return 'pathofexile' in r.stdout.lower()


def free_gb():
    """Сколько памяти Windows ещё даст программам, ГБ: свободная или остаток общего предела (память и файл подкачки) — что
    меньше. Предел кончается и при свободной памяти: его занимает всё, что программы запросили."""
    class Status(ctypes.Structure):
        _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in (
            'phys', 'phys_free', 'limit', 'limit_free', 'virtual', 'virtual_free', 'extended')]
    m = Status()
    m.length = ctypes.sizeof(m)
    try:
        ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    except (AttributeError, OSError):
        return math.inf
    return min(m.phys_free, m.limit_free) / 2 ** 30 if ok else math.inf


def fx_workers():
    """Сколько процессов рисуют эффекты: не больше, чем задано в boss_fx, и столько, на сколько хватит памяти."""
    import boss_fx
    game = game_running()
    most, spare = (boss_fx.WORKERS_GAME, SPARE_GAME) if game else (boss_fx.WORKERS_FREE, SPARE_FREE)
    return int(max(1, min(most, (free_gb() - spare) / FX_GB)))


# ---------- данные игры

def own_hits(bosses):
    """Удары самого босса на каждой странице расчёта. Напарника босса (mate в расчёте сайта: Эсси у Паулиуса) играет другое тело, а
    связка — одна модель одного монстра."""
    return {slug: dict(b, attacks=[a for a in b['attacks'] if not a.get('mate')]) for slug, b in bosses.items()}


class Game:
    """Файлы игры (game_files.Files или такой же объект с get / text / image / oodle), таблицы клиента и расчёт сайта."""

    def __init__(self, files, dat, calc):
        self.files, self.dat, self.calc_file = files, dat, calc
        self.tables = boss_pics.Tables(dat)
        self.mv = self.tables.mv
        body = json.loads(Path(calc).read_text(encoding='utf-8'))
        self.version = (body.get('head') or {}).get('game') or Path(calc).stem.split('-', 1)[-1]
        self.calc = own_hits(body['bosses'])
        self._t = {}

    def table(self, name):
        if name not in self._t:
            self._t[name] = self.tables.load(name)
        return self._t[name]

    @property
    def ge(self):
        if 'ge' not in self._t:
            self._t['ge'] = {r['Id']: r for r in self.table('GrantedEffects')}
        return self._t['ge']


def as_text(raw):
    """Текст файла игры: UTF-16 (с меткой или без) или UTF-8."""
    if raw[:2] == b'\xff\xfe':
        return raw[2:].decode('utf-16-le')
    if len(raw) > 1 and raw[1] == 0:
        return raw.decode('utf-16-le')
    return (raw[3:] if raw[:3] == b'\xef\xbb\xbf' else raw).decode('utf-8')


def dust_in(text):
    """Цвет пыли в настройках зоны (.env) или None."""
    try:
        dust = (json.loads(text[text.index('{'):]).get('area') or {}).get('dust_color')
    except ValueError:
        return None
    return [float(x) for x in dust] if dust else None


def print_of(path, data):
    """Отпечаток файла игры — sha256 его байтов. Из настроек зоны (.env) петли берут один цвет пыли — в отпечатке только он: свет,
    туман и звуки зон патчи правят часто (1.0.1 — Кровавый лес), а петля от этого та же."""
    return sha(canon(dust_in(as_text(data)))) if path.lower().endswith('.env') else sha(data)


class Recorder:
    """Файлы игры с записью прочитанного: {путь: отпечаток (print_of)} — отпечаток петли для пересборки. shared — общий кэш
    отпечатков (и байтов скелетов и .ao) между петлями; touch — записать файл, уже прочитанный раньше (кэш скелетов)."""

    KEEP = ('.ast', '.ao')

    def __init__(self, files, shared=None):
        self.files = files
        self.oodle = files.oodle
        self.shared = shared if shared is not None else {}
        self.shared.setdefault('sha', {})
        self.shared.setdefault('raw', {})
        self.read = {}

    def get(self, path, high_first=False):
        data = self.files.get(path, high_first)
        key = (path, high_first)
        if key not in self.shared['sha']:
            self.shared['sha'][key] = print_of(path, data)
            if path.lower().endswith(self.KEEP):
                self.shared['raw'][path] = data
        self.read[path] = self.shared['sha'][key]
        return data

    def touch(self, path):
        key = (path, False)
        if key in self.shared['sha']:
            self.read[path] = self.shared['sha'][key]
        else:
            self.get(path)

    def text(self, path):
        return as_text(self.get(path))

    def dds(self, path):
        """Текстура байтами: полная, а нет её — малая из заголовка (как Files.dds)."""
        try:
            raw = self.get(path, high_first=True)
            if raw[:4] == b'DDS ':
                return raw
        except KeyError:
            pass
        raw = self.get(path + '.header')
        at = raw.find(b'DDS ')
        if at < 0:
            raise KeyError(path)
        return raw[at:]

    def image(self, path):
        return game_files.open_dds(self.dds(path))

    def touch_image(self, path):
        """Прочитать текстуру, как image, но без разбора картинки — только запись в отпечаток."""
        try:
            if self.get(path, high_first=True)[:4] == b'DDS ':
                return
        except KeyError:
            pass
        self.get(path + '.header')


def turned(name):
    """Имя движения в parts -> (анимация скелета, на сколько градусов босс уже повёрнут, когда её начинает). «анимация@градусы» — то же движение после
    разворота: порочный волк бьёт назад и остаётся лицом туда, куда бил (GetOrientation() + 180 в его сценарии), а следующий такой же удар
    возвращает его. Без него петля удара с разворотом рвётся: конец смотрит назад, начало — вперёд."""
    base, _at, deg = (name or '').partition('@')
    return base, float(deg or 0.0)


class Reader(boss_model.Reader):
    """Reader картинок боссов + кэш скелетов (общий для петель связки) и запись анимаций, взятых из каждого скелета."""

    def __init__(self, files, log=None, cache=None):
        super().__init__(files, log)
        self.cache = cache if cache is not None else {}
        self.used = {}           # скелет -> анимации петли из него
        self.beat = None         # (кадр петли, сколько их) — на каком месте круга добавочный слой (over)
        self.ground = {}         # добавочная анимация -> её основа (grounds_of)
        self.moves = {}          # анимация тела -> {держимая вещь: её анимация} (subs_of)
        self.more = {}           # вещь -> [(её кость, что висит на ней)]
        self.rides = {}          # (скелет, анимация) тела на теле -> его дорожки и их круг (ride)
        self.now = ('', 0.0)     # анимация тела и её кадр, которые сейчас ставит pose

    def plain(self, path, anim=None, add=None):
        """Скелет, как он записан: ключи — на кадрах самой анимации. Так его читают объекты эффектов: у них свои часы (boss_fx.Thing)."""
        if hasattr(self.files, 'touch'):
            self.files.touch(path)
        for a in (anim, add):
            if a:
                self.used.setdefault(path, set()).add(a)
        key = (path, anim, add)
        if key not in self.cache:
            self.cache[key] = super().skeleton(path, anim, add)
            if anim in self.ground and self.cache[key]['tracks']:
                self.used[path].add(self.ground[anim])
                self.cache[key] = upon(self.cache[key], super().skeleton(path, self.ground[anim]))
        return self.cache[key]

    def held_parts(self, obj, W, depth=0, body=None):
        """Держимая вещь движется вместе с телом: её анимация — из той же строки файла действий (subanim), по тем же часам; на ней самой висят
        свои вещи (more). Нет ни того ни другого — как прежде: стоит в позе стойки."""
        clip, more = self.moves.get(self.now[0], {}).get(obj.lower()), self.more.get(obj.lower(), ())
        if clip or more:
            return self.parts_of(obj, clip or self.subs.get(obj.lower()), self.now[1] if clip else 0.0, W, depth, extra=more, body=body)
        return super().held_parts(obj, W, depth, body)

    def skeleton(self, path, anim=None, add=None):
        """Он же с ключами на кадрах петли — для тела; «анимация@градусы» — с повёрнутым корнем (turned)."""
        base, deg = turned(anim)
        if deg:
            key = ('на кадрах петли', path, anim, add)
            if key not in self.cache:
                self.cache[key] = swung(self.skeleton(path, base, add), [[0.0, deg], [1.0, deg]])
            return self.cache[key]
        if add and self.beat:
            return self.layer(path, anim, add).on(self.skeleton(path, anim), self.beat[0])
        sk, key = self.plain(path, anim, add), ('на кадрах петли', path, anim, add)
        if key not in self.cache:
            self.cache[key] = in_frames(sk, add)
        return self.cache[key]

    def layer(self, path, anim, add):
        """Добавочный слой add на кадрах петли."""
        self.used.setdefault(path, set()).add(add)      # в отпечаток петли слой входит и тогда, когда его прочла соседняя
        key = ('слой', path, add, self.beat[1])
        if key not in self.cache:
            self.cache[key] = Layer(in_frames(self.plain(path, anim, add), add)['add'], self.beat[1])
        return self.cache[key]

    def over(self, add, n, total):
        """Дальше тело берётся с добавочным слоем add, каким он идёт в кадре n петли из total кадров; None — без слоя."""
        self.append, self.beat = add, (n, total) if add else None

    def ride(self, riders, n, total):
        """Тела на теле (riders) шевелятся сами, что бы ни делал босс: их скелеты — уже в кадре n петли из total. Круг у каждого свой (Layer): в петле их целое
        число, а в короткой движение переходит к своему началу — на стыке никто не дёрнется."""
        for obj, clip in riders.items():
            path = self.ao_info(obj)['skeleton']
            if (path, clip) not in self.rides:
                sk = self.skeleton(path, clip)
                self.rides[path, clip] = sk, Layer(sk['tracks'], total)
            sk, lap = self.rides[path, clip]
            self.put(path, clip, dict(sk, tracks={**sk['tracks'], **lap.at(n)}))

    def put(self, path, anim, sk):
        """Анимацией anim тела дальше служит sk — уже на кадрах петли; только у этого читателя, не у общего кэша."""
        self.cache = dict(self.cache)
        self.cache['на кадрах петли', path, anim, None] = sk


class Layer:
    """Добавочный слой (append_anim файла действий): движение поверх любого другого — щупальца шевелятся, что бы босс ни делал.
    Идёт своим кругом. Чтобы на стыке петли он не дёрнулся, кругов в ней целое число: круг быстрее или медленнее своего не больше чем
    в LAYER раз. В короткой петле так не выходит — там слой всю петлю переходит к своему началу."""

    def __init__(self, tracks, total):
        moves = lambda k, unit: k is not None and np.abs(np.abs(k[:, 1:]) - unit).max() > 1e-4
        self.tracks = {b: tr for b, tr in tracks.items() if moves(tr[0], 1.0) or moves(tr[1], (0, 0, 0, 1)) or moves(tr[2], 0.0)}
        self.long = max([float(k[-1, 0]) for tr in self.tracks.values() for k in tr if k is not None], default=0.0) or 1.0
        self.total, self.seen, self.pace = total, {}, max(round(total / self.long), 1) * self.long / total
        self.whole = 1 / LAYER <= self.pace <= LAYER
        self.pace = self.pace if self.whole else 1.0

    def at(self, n):
        """{кость: дорожки из одного ключа} — слой в кадре n петли."""
        n = round(min(max(float(n), 0.0), float(self.total)), 3)
        if n not in self.seen:
            self.seen[n] = {b: tuple(None if k is None else self.key(k, n) for k in tr) for b, tr in self.tracks.items()}
        return self.seen[n]

    def key(self, keys, n):
        size = keys.shape[1] - 1
        v = smooth(keys, n * self.pace % self.long, size)
        if not self.whole:
            w, to = n / self.total, smooth(keys, (n - self.total) % self.long, size)
            w = w * w * (3 - 2 * w)
            v = v * (1 - w) + (-to if size == 4 and float(v @ to) < 0 else to) * w
            v = v / np.linalg.norm(v) if size == 4 else v
        return np.concatenate([[0.0], v])[None].astype(np.float32)

    def on(self, sk, n):
        return dict(sk, add=self.at(n))


def layers_of(text):
    """{анимация: её добавочный слой} — append_anim строк файла действий."""
    out = {}
    for raw in text.splitlines():
        m = re.search(r'(?:=|\bthen)\s*"([^"]+)"(.*)$', raw.split('//')[0])
        e = m and re.search(r'append_anim\s*"([^"]+)"', m.group(2))
        if e:
            out.setdefault(m.group(1).split(',')[0].strip(), e.group(1))
    return out


def grounds_of(text):
    """{добавочная анимация: её основа} — действия вида «"X" base_layer_override Idle …»: X записана приращениями к тому, что босс делает и так.
    Основа — стойка того же блока файла действий, нет в нём своей — общая."""
    acts, out = parse_act(text), {}
    idle = {block: clips.split(',')[0].strip() for block, (clips, _e) in (acts.get('Idle') or {}).items()}
    for m in re.finditer(r'^\s*(\w+)\s*=\s*"([^"]+)"[^\n]*\bbase_layer_override\s+Idle\b', re.sub(r'//[^\n]*', '', text), re.M):
        block = next((b for b, (clips, _e) in acts[m.group(1)].items() if clips == m.group(2)), 'common')
        if idle.get(block) or idle.get('common'):
            out[m.group(2).split(',')[0].strip()] = idle.get(block) or idle['common']
    return out


def subs_of(text):
    """{анимация тела: {вещь: её анимация}} — «"X" subanim "<вещь>" "Y" …» строк файла действий: то, что босс держит, движется по его часам."""
    out = {}
    for m in re.finditer(r'^\s*\w+\s*=\s*"([^"]+)"([^\n]*\bsubanim[^\n]*)', re.sub(r'//[^\n]*', '', text), re.M):
        out.setdefault(m.group(1).split(',')[0].strip(), {}).update(
            {a.lower(): n for a, n in re.findall(r'\bsubanim(?:_continue)?\s+"([^"]+)"\s+"([^"]+)"', m.group(2))})
    return out


def upon(sk, base):
    """Добавочная анимация sk на своей основе base, сведённая в обычную: матрица кости — добавка · основа (boss_model.world), на каждом
    кадре добавки; основа тем временем идёт своим кругом."""
    last = lambda tracks: max((float(k[-1, 0]) for tr in tracks.values() for k in tr if k is not None), default=0.0)
    n, long, pace = int(round(last(sk['tracks']))), last(base['tracks']) or 1.0, float(base['anim']['fps'] or FPS) / float(sk['anim']['fps'] or FPS)
    tracks = {}
    for i, bone in enumerate(sk['bones']):
        own, low = sk['tracks'].get(i), base['tracks'].get(i)
        if not own and not low:
            continue
        m = np.array([boss_model.local(bone, low, k * pace % long) for k in range(n + 1)])
        if own:
            m = np.array([boss_model.local({'m': np.eye(4)}, own, k) for k in range(n + 1)]) @ m
        size = np.linalg.norm(m[:, :3, :3], axis=2)
        size[:, 0] *= np.sign(np.linalg.det(m[:, :3, :3]))
        at = np.arange(n + 1, dtype=float)[:, None]
        tracks[i] = tuple(np.concatenate([at, v], 1).astype(np.float32) for v in (size, quats(m[:, :3, :3] / size[:, :, None]), m[:, 3, :3]))
    return dict(sk, tracks=tracks)


def quats(rows):
    """Кватернионы (x, y, z, w) строчных матриц поворота — обратное boss_model.quat_matrix; соседние — одного знака."""
    m = np.swapaxes(np.asarray(rows, float), 1, 2)
    xx, yy, zz = m[:, 0, 0], m[:, 1, 1], m[:, 2, 2]
    four = np.stack([1 + xx - yy - zz, 1 - xx + yy - zz, 1 - xx - yy + zz, 1 + xx + yy + zz], 1)      # 4x², 4y², 4z², 4w²
    a, b, c = m[:, 2, 1] - m[:, 1, 2], m[:, 0, 2] - m[:, 2, 0], m[:, 1, 0] - m[:, 0, 1]
    d, e, f = m[:, 0, 1] + m[:, 1, 0], m[:, 0, 2] + m[:, 2, 0], m[:, 1, 2] + m[:, 2, 1]
    by = [np.stack(x, 1) for x in ((four[:, 0], d, e, a), (d, four[:, 1], f, b), (e, f, four[:, 2], c), (a, b, c, four[:, 3]))]
    q = np.stack(by)[four.argmax(1), np.arange(len(m))]
    q = q / np.linalg.norm(q, axis=1, keepdims=True)
    for k in range(1, len(q)):
        if q[k] @ q[k - 1] < 0:
            q[k] = -q[k]
    return q


def in_frames(sk, add=None):
    """Скелет с ключами на кадрах петли: у четверти боссов есть удары, записанные на 60 или 24 кадрах в секунду, а не на FPS."""
    rate = {a['name']: float(a['fps'] or FPS) for a in sk['anims'] or []}
    own = rate.get((sk.get('anim') or {}).get('name'), float(FPS))
    more = {'tracks': own} if own != FPS else {}
    more.update({'add': rate[add]} if add and sk.get('add') is not None and rate.get(add, float(FPS)) != FPS else {})
    if not more:
        return sk
    on = lambda keys, r: None if keys is None else np.concatenate([keys[:, :1] * (FPS / r), keys[:, 1:]], 1).astype(keys.dtype)
    out = dict(sk, **{k: {b: tuple(on(q, r) for q in tr) for b, tr in sk[k].items()} for k, r in more.items()})
    return dict(out, anim=dict(sk['anim'], fps=FPS)) if 'tracks' in more else out


def smooth(keys, t, n):
    """Значение ключа в момент t плавно: между ключами — линейно, повороты — нормированно (у картинок — ступенькой)."""
    if keys is None:
        return None
    ts = keys[:, 0]
    if t <= ts[0] or len(ts) == 1:
        return keys[0, 1:1 + n].astype(np.float64)
    if t >= ts[-1]:
        return keys[-1, 1:1 + n].astype(np.float64)
    i = int(np.searchsorted(ts, t, side='right') - 1)
    a, b = keys[i, 1:1 + n].astype(np.float64), keys[i + 1, 1:1 + n].astype(np.float64)
    u = (t - ts[i]) / max(ts[i + 1] - ts[i], 1e-9)
    if n == 4 and float(a @ b) < 0:
        b = -b
    v = a + (b - a) * u
    return v / np.linalg.norm(v) if n == 4 else v


@contextlib.contextmanager
def smooth_keys(cache=None):
    """На время выгрузки петли: ключи анимаций плавно и сетки (.smd) из кэша — модуль boss_model возвращается как был."""
    old_sample, old_smd = boss_model.sample, boss_model.smd
    cache = cache if cache is not None else {}

    def smd_cached(data, path='', box=None):
        k = (path, tuple(box) if box else None)
        if k not in cache:
            cache[k] = old_smd(data, path, box)
        return cache[k]
    boss_model.sample, boss_model.smd = smooth, smd_cached
    try:
        yield
    finally:
        boss_model.sample, boss_model.smd = old_sample, old_smd


# ---------- файл действий и разбор ударов

def parse_act(text):
    """{действие: {блок: (анимация, эффект .ao или None)}} файла действий: блок — 'common' (общий) или имя stance;
    «@Другое» — ссылка на действие (разрешает plan_variety)."""
    out, stack, pending = {}, [], None
    for raw in text.splitlines():
        line = raw.split('//')[0].strip()
        if not line:
            continue
        if re.match(r'animated_object\s+"', line):
            pending = 'common'
            continue
        m = re.match(r'stance\s+(\w+)', line)
        if m:
            pending = m.group(1)
            continue
        if line == '{':
            stack.append(pending or (stack[-1] if stack else 'common'))
            pending = None
            continue
        if line in ('}', '};'):
            if stack:
                stack.pop()
            continue
        m = re.match(r'^(\w+)\s*=\s*"([^"]*)"(.*)$', line)
        if m:
            e = re.search(r'effect(?:_detached)?\s+"([^"]+)"', m.group(3))
            out.setdefault(m.group(1), {})[stack[-1] if stack else 'common'] = (m.group(2), e.group(1) if e else None)
    return out


def movement_speed(text):
    """Бег файла действий (movement_speed), единиц игры в секунду; нет — 0."""
    m = re.search(r'movement_speed\s+([\d.]+)', text)
    return float(m.group(1)) if m else 0.0


def walks_of(acts):
    """Анимации обычного хода (Run файла действий), кроме тех, что идут в разбеге: удар, который играет сам ход, едет со скоростью бега."""
    names = lambda action: {r[0].split(',')[0].strip() for r in (acts.get(action) or {}).values()}
    return names('Run') - names('Charge')


def walk_speed(plan, clip=None):
    """Скорость обычного хода в петле, единиц в секунду: из файла действий, а названа в правиле (walk) — оттуда. Файл пишет её для босса в сто
    процентов роста; у крупного она во столько же раз больше (stride): 117 × 3 = 351 у Отделителя, в таблице разновидностей у него 33 клетки по
    250 / 23 — 359. У стойки со своим movement_speed ход clip — её: клубок Отделителя катится 292 × 3 = 876, столько же на записи боя.
    У босса обычного роста то же с recipe 5 (sinks): Бахлак в смерче едет 150, а бежит 300."""
    if plan.get('walk') or not (plan.get('stride') or plan.get('sinks')):
        return plan.get('walk') or movement_speed(plan['act_text'])
    own = [m for m in re.findall(r'\bstance\s+\w+\s*\{([^{}]*)\}', plan['act_text']) if re.search(r'\bRun\s*=\s*"%s"' % re.escape(clip or ''), m)]
    return (max(map(movement_speed, own), default=0.0) or movement_speed(plan['act_text'])) * (plan['size'] if plan.get('stride') else 1.0)


def walk_of(rules):
    """walk правила — {"speed", "why"}: своя скорость хода, чтобы за петлю пол прошёл целое число клеток и сетка на стыке не дёргалась."""
    w = rules['walk']
    if set(w) != {'speed', 'why'} or not w['why'] or not float(w['speed']) > 0:
        raise Refused('правило: walk — нужны speed больше нуля и why')
    return float(w['speed'])


def word_in(word, piece):
    """Слово стойки в Id части — с большой буквы и целым словом: «Bell» есть в «CrowbellBellCharge», но не в
    «Crowbell» (имя босса) и не в «Bellow»."""
    return re.search(r'%s(?![a-z])' % re.escape(word), piece) is not None


def load_rules(name, folder=RULES):
    """Правило связки (catalog/clips-rules/<связка>.json) или {} — правила нет. like — связка с тем же скелетом и теми же
    ударами: чего в этом правиле нет, берётся из её правила, кроме accepted и folder (принимают и заменяют каждую связку
    отдельно). Свои эффекты у такой связки — только effects.hits названных в нём анимаций: остальные эффекты общие."""
    p = Path(folder) / ('%s.json' % name)
    if not p.is_file():
        return {}
    rules = json.loads(p.read_text(encoding='utf-8'))
    if rules.get('like'):
        base = json.loads((Path(folder) / ('%s.json' % rules['like'])).read_text(encoding='utf-8'))
        if base.get('like'):
            raise Refused('правило %s берётся из %s, а оно само — из %s' % (name, rules['like'], base['like']))
        own, shared = rules.get('effects'), base.get('effects') or {}
        rules = dict({k: v for k, v in base.items() if k not in ('accepted', 'folder')}, **rules)
        if own is not None:
            if set(own) != {'hits'}:
                raise Refused('правило %s: при like своими бывают только effects.hits' % name)
            rules['effects'] = dict(shared, hits=dict(shared.get('hits') or {}, **own['hits']))
    return rules


def stances_of(rules):
    """Стойки связки по порядку показа: [{key, word, act, state, names}]. Стойка без слова — общий блок (одна); нет
    стоек в правиле — одна стойка main (имён нет: строка стоек пустая)."""
    st = [dict(s) for s in (rules.get('stances') or [{'key': 'main', 'act': 'common', 'names': {}}])]
    plain = [s for s in st if not s.get('word')]
    if len(plain) != 1:
        raise Refused('правило: стойка без слова (общий блок) должна быть одна, а их %d' % len(plain))
    for s in st:
        s.setdefault('act', 'common')
        s.setdefault('names', {})
        if 'phase' in s and (type(s['phase']) is not int or s['phase'] < 0 or s['names']):
            raise Refused('правило: phase стойки — номер фазы из расчёта сайта (с 0), а имя ей дают слова сайта, не names')
    return st


def phase_names(game, pages, n):
    """Имя фазы n босса страниц pages на десяти языках — слово раздела сайта (words.<код>.json, manual): над карточками сайта и под петлёй в
    программе оно одно."""
    keys = {(game.calc[p].get('phases') or [])[n:n + 1] and game.calc[p]['phases'][n]['name'] or None for p in pages}
    if len(keys) != 1 or None in keys:
        raise Refused('правило: фазы %d у босса страниц %s в расчёте сайта нет или она у них разная' % (n, ', '.join(pages)))
    key, out = keys.pop(), {}
    for lang in LANGS:
        path = Path(game.calc_file).parent / ('words.%s.json' % lang)
        out[lang] = (json.loads(path.read_text(encoding='utf-8')).get('manual') or {}).get(key) or ''
    lost = sorted(lang for lang in LANGS if not out[lang])
    if lost:
        raise Refused('у фазы %s нет слова на языках %s (words.<код>.json сайта)' % (key, ', '.join(lost)))
    return out


def in_phase(game, pages, plan, whose):
    """Стойки с phase: имя — слово сайта, а каждый удар их петель и в расчёте сайта — этой фазы (иначе под петлёй стояло бы чужое имя)."""
    told = {s['key']: s['phase'] for s in plan['stances'] if 'phase' in s}
    for s in plan['stances']:
        if 'phase' in s:
            s['names'] = phase_names(game, pages, s['phase'])
    of = {a['key']: a.get('phase') for p in pages for a in game.calc[p]['attacks'] + (game.calc[p].get('others') or [])}
    for lp in plan['loops']:
        for h in lp['hits'] if lp['stance'] in told else ():
            if of.get(h) != told[lp['stance']]:
                raise Refused('правило: удар %s у %s — фазы %s, а стойка %s — фазы %s' % (h, whose, of.get(h), lp['stance'], told[lp['stance']]))


def hit_fixes(rules, stances):
    """Поправки правила по ударам: {ключ удара: {clips: [[звено цепочки, …], …], stance, events: [имена событий],
    after: секунды}}. clips — петли удара вместо действий его частей: имя анимации, отрезка игры (view_of) или отрезка
    правила (parts) либо цепочка имён; пустой список — своего движения у удара нет, хотя действие у его части записано (приём,
    который игра больше не играет); звено «_under» — тело уходит под пол и едет под ним. Отрезок правила в конце
    цепочки — хвост: босс уже в покое, а его удар на полу ещё бьёт; конец хвоста переходит в начало петли. events —
    какие события анимаций считать попаданиями этого удара (у двух ударов может быть одна петля и разные мгновения),
    after — через сколько секунд после них он достаёт (объект на полу бьёт не сразу); {имя события: секунды} — у каждого своё. same — почему удар на страницах связки один
    и тот же, хотя части у него записаны по-разному (на одной странице игра считает уроном и сам вылет, на другой — только взрыв)."""
    keys = {s['key'] for s in stances}
    plain = next(s['key'] for s in stances if not s.get('word'))
    out = {}
    for key, fix in (rules.get('hits') or {}).items():
        unknown = set(fix) - {'clips', 'stance', 'events', 'after', 'same', 'why'}
        if unknown:
            raise Refused('правило: у удара %s неизвестные поля %s' % (key, ', '.join(sorted(unknown))))
        wait = fix.get('after')
        if 'after' in fix and not (fix.get('events') and (set(wait) <= set(fix['events']) and wait and all(float(x) > 0 for x in wait.values()) if isinstance(wait, dict) else float(wait) > 0)):
            raise Refused('правило: у удара %s after — секунды после его events' % key)
        if 'same' in fix and not str(fix['same'] or '').strip():
            raise Refused('правило: у удара %s same — словами, почему это один приём' % key)
        if fix.get('stance', plain) not in keys:
            raise Refused('правило: у удара %s нет такой стойки — %s' % (key, fix['stance']))
        clips = [[c] if isinstance(c, str) else [link_of(x, key) for x in c] for c in fix.get('clips') or []]
        if any(not c or UNDER in (c[0], c[-1]) for c in clips):
            raise Refused('правило: цепочка удара %s должна начинаться и кончаться анимацией' % key)
        out[key] = {'clips': clips, 'stance': fix.get('stance', plain), 'events': fix.get('events'), 'after': fix.get('after'), 'same': bool(fix.get('same')), 'still': 'clips' in fix and not clips}
    return out


def link_of(link, key):
    """Звено цепочки правила: имя анимации или [имя, сколько раз] — стойка, которая повторяется, пока идёт приём."""
    if isinstance(link, str):
        return link
    if not isinstance(link, list) or len(link) != 2 or not isinstance(link[0], str) or type(link[1]) is not int or link[1] < 2 or link[0] == UNDER:
        raise Refused('правило: у удара %s звено цепочки — имя анимации или [имя, сколько раз], а не %s' % (key, json.dumps(link, ensure_ascii=False)))
    return tuple(link)


def stance_by_word(piece, stances):
    for s in stances:
        if s.get('word') and word_in(s['word'], piece):
            return s
    return None


def moving(game, pieces, acts):
    """Части удара, которые двигают тело: [(часть, действие)] — у части есть действие, и оно есть в файле действий.
    Часть с «Trigger» в Id запускает другая часть, само тело её не играет: она в счёт, только если других нет."""
    an = game.table('Animation')
    out = []
    for p in pieces:
        g = game.ge.get(p)
        if g and g.get('Animation') is not None and acts.get(an[g['Animation']]['Id']):
            out.append((p, an[g['Animation']]['Id']))
    return [x for x in out if 'Trigger' not in x[0]] or out


def swings(game, piece):
    """Бьёт ли часть в упор (умение melee): урон такой части идёт по окнам melee_data её анимации. У остальных
    (по области, рывок, прыжок, снаряды) — по событиям contact, smash, geotrigger."""
    g = game.ge.get(piece) or {}
    return g.get('ActiveSkill') is not None and game.table('ActiveSkills')[g['ActiveSkill']].get('Id') == 'melee'


def plan_variety(game, vid, attacks, stances, fixes=None):
    """Разбор ударов одной разновидности -> (петли {ключ: петля}, удары без своего движения [ключ удара], отказы
    [(ключ удара, часть, почему)], текст файла действий). Петля: {key, stance, act, seq: [[анимация, повторы]],
    action, effect, hits: [ключи ударов]}. Удар без петель, у которого часть не разобралась (отказ), — не «без своего
    движения»: в index.json ему записи нет (связка остаётся без index.json, причина — отказ). fixes — поправки правила
    (hit_fixes): удар с clips берёт петли из них."""
    v = game.mv[vid]
    act_path = (v.get('ACTFiles') or [None])[0]
    if not act_path and not v.get('text'):
        raise Refused('у разновидности %s нет файла действий (ACTFiles)' % vid)
    text = v.get('text') or game.files.text(act_path)
    acts = parse_act(text)
    by_block = {s['act']: s for s in stances}
    plain = next(s for s in stances if not s.get('word'))
    loops, silent, refused = {}, [], []
    for a in attacks:
        got = False
        bad = len(refused)
        fix = (fixes or {}).get(a['key']) or {}
        for chain in fix.get('clips') or []:
            st = next(s for s in stances if s['key'] == fix['stance'])
            chain = [x if isinstance(x, tuple) else (x, 1) for x in chain]
            key = '%s-%s' % (st['key'], '-'.join(c for c, _r in chain if c != UNDER))
            lp = loops.setdefault(key, {'key': key, 'stance': st['key'], 'act': st['act'], 'seq': [[c, r] for c, r in chain],
                                        'action': None, 'effect': None, 'hits': [], 'melee': False})
            if a['key'] not in lp['hits']:
                lp['hits'].append(a['key'])
            lp['melee'] |= any(swings(game, p) for p in a['pieces'])
            got = True
        for p, action in [] if got or fix.get('still') else moving(game, a['pieces'], acts):
            rows = acts[action]
            st = stance_by_word(p, stances)
            if st is not None:
                block = st['act'] if st['act'] in rows else ('common' if 'common' in rows else None)
                if block is None:
                    refused.append((a['key'], p, 'действия %s нет ни в блоке %s, ни в общем' % (action, st['act'])))
                    continue
            elif 'common' in rows:
                st, block = plain, 'common'
            else:
                only = sorted(rows)
                if len(only) != 1 or only[0] not in by_block:
                    refused.append((a['key'], p, 'действие %s только в блоках %s, слова стойки в Id нет'
                                    % (action, ', '.join(only))))
                    continue
                block = only[0]
                st = by_block[block]
            clip, eff = rows[block]
            for _ in range(8):                # «@Другое» — строка другого действия той же стойки
                if not clip.startswith('@'):
                    break
                ref = acts.get(clip[1:]) or {}
                if block not in ref and 'common' not in ref:
                    break
                clip, eff = ref.get(block, ref.get('common'))
            if clip.startswith('@') or not clip:
                refused.append((a['key'], p, 'ссылка %s не разрешилась' % clip))
                continue
            clip = clip.split(',')[0].strip()
            seq = [[clip, 1]]
            if action == 'ChargeStart':
                for name, rep in (('Charge', CHARGE_LOOPS), ('ChargeEnd', 1)):
                    row = acts.get(name) or {}
                    got_row = row.get(block) or row.get('common')
                    if got_row:
                        seq.append([got_row[0].split(',')[0].strip(), rep])
            key = '%s-%s' % (st['key'], clip)
            lp = loops.setdefault(key, {'key': key, 'stance': st['key'], 'act': block, 'seq': seq, 'action': action,
                                        'effect': eff, 'hits': [], 'melee': False})
            if a['key'] not in lp['hits']:
                lp['hits'].append(a['key'])
            lp['melee'] |= swings(game, p)
            got = True
        if not got and len(refused) == bad:
            silent.append(a['key'])
    return loops, silent, refused, text


def charge_speed(game, act_text, attacks):
    """Скорость разбега, единиц в секунду: бег файла действий × (1 + base_movement_velocity_+% / 100) — наибольший у
    частей ударов связки (у вороны +45 стоит на части удара «Рывок», а цепочку разбега играет «Таранный разбег»)."""
    ss, st = game.table('GrantedEffectStatSets'), game.table('Stats')
    pct = 0.0
    for a in attacks:
        for p in a['pieces']:
            g = game.ge.get(p)
            if not g or g.get('StatSet') is None:
                continue
            s = ss[g['StatSet']]
            for i, v in zip(s.get('ConstantStats') or [], s.get('ConstantStatsValues') or []):
                if st[i]['Id'] == 'base_movement_velocity_+%':
                    pct = max(pct, float(v))
    return movement_speed(act_text) * (1 + pct / 100)


def state_attachments(files, variety, state):
    """Вещи, которые сценарий монстра навешивает в состоянии state: «on_state_<state>_1 / create_state_<state>_1 =
    { AddAttached( '<объект>', <кость>, … ) }» в .ot разновидности (BaseMonsterTypeIndex, InheritsFrom) и в том, что он
    наследует. -> [(кость, объект)] по порядку файла."""
    out, seen = [], set()
    pat = re.compile(r'(?:on|create)_state_%s_1\s*=\s*\{([^{}]*)\}' % re.escape(state))

    def read(path):
        if path.lower() in seen:
            return
        seen.add(path.lower())
        try:
            t = files.text(path)
        except KeyError:
            return
        t = re.sub(r'//[^\n]*', '', t)
        for body in pat.findall(t):
            for obj, bone in re.findall(r"AddAttached\(\s*'([^']+)'\s*,\s*(\w+)", body):
                if (bone, obj) not in out:
                    out.append((bone, obj))
        for m in re.finditer(r'^\s*extends\s+"([^"]+)"', t, re.M):
            if m.group(1).lower() not in ('metadata/parent', 'nothing'):
                read(m.group(1) + '.ot')
    for ot in [variety.get('BaseMonsterTypeIndex') or variety['Id']] + list(variety.get('InheritsFrom') or []):
        read(ot + '.ot')
    return out


def scenario(files, variety):
    """Тексты сценария монстра (.ot): разновидности и всего, что она наследует, по порядку чтения."""
    names = [variety.get('BaseMonsterTypeIndex') or variety['Id']] + list(variety.get('InheritsFrom') or [])
    out, seen, queue = [], set(), [(x + '.ot').lower() for x in names if x]          # у предмета (помощник object) сценария нет
    while queue:
        path = queue.pop(0)
        if path in seen:
            continue
        seen.add(path)
        try:
            text = re.sub(r'//[^\n]*|/\*.*?\*/', '', files.text(path), flags=re.S)
        except KeyError:
            continue
        out.append(text)
        queue += [m.lower() + '.ot' for m in re.findall(r'^\s*extends\s+"([^"]+)"', text, re.M) if m.lower() not in ('metadata/parent', 'nothing')]
    return out


def held_of(files, variety, holds):
    """holds стойки — [[кость, объект(, сценарий)], …]: что сценарий вешает на босса, едва тот появился (on_construction_complete, AddAttached), —
    большой меч графа Жеонора. Какая из рук — решает условие сценария, поэтому кость называет правило, а объект и кость обязаны быть в сценарии.
    Вешает сценарий другого (машина Дориани — на него самого) — третьим стоит его .ot без расширения; вещь на вещи — «<вещь>#<её кость>»."""
    own = scenario(files, variety)
    for bone, obj, *by in holds:
        texts = scenario(files, {'Id': by[0]}) if by else own
        if not any(re.search(r"AddAttached\(\s*'%s'\s*,\s*%s(?!\w)" % (re.escape(obj), re.escape(bone.split('#')[-1])), t) for t in texts):
            raise Refused('правило: сценарий %s не вешает %s на %s (AddAttached)' % (by[0] if by else variety['Id'], obj, bone))
    return [(bone, obj) for bone, obj, *_by in holds]


def wheel_of(files, variety):
    """Клубок, который катится: сценарий монстра по событию тела прячет его сетку и ставит на кость вещь, а игра крутит её от пройденного пути —
    on_event_<имя> = { AddWheel( '<вещь>', <кость>, <радиус> ) … }; снимает её ClearWheels() по другому событию.
    -> {ao, bone, radius, on, off} или None."""
    added = cleared = None
    for text in scenario(files, variety):
        for m in re.finditer(r'\bon_event_(\w+)\s*=\s*\{', text):
            deep, end = 1, m.end()
            while deep and end < len(text):
                deep += {'{': 1, '}': -1}.get(text[end], 0)
                end += 1
            told = text[m.end():end]
            w = re.search(r"AddWheel\(\s*'([^']+)'\s*,\s*(\w+)\s*,\s*([\d.]+)\s*\)", told)
            added = added or (w and dict(ao=w.group(1), bone=w.group(2), radius=float(w.group(3)), on=m.group(1)))
            cleared = cleared or ('ClearWheels(' in told and m.group(1)) or None
    return dict(added, off=cleared) if added and cleared else None


def rolls(rd, skeleton, wheel, size, frames, seg, events, body, base, maps, P, root):
    """Кадры, где вместо тела катится клубок (wheel_of): в P на места вершин тела встают его вершины. У клубка своя анимация и свои часы — с мгновения,
    как его поставили; он держится за кость тела и повёрнут на пройденный путь, делённый на радиус. Частей, которых у него нет (хвосты), не видно:
    их вершины — в его середине. -> [(первый кадр, последний)]."""
    ends = np.cumsum([0] + [len(m) for m in maps])
    text, axes = rd.files.text(wheel['ao']), np.array([1.0, -1.0, -1.0])
    clip = re.search(r'default_animation\s*=\s*"([^"]+)"', text).group(1)
    down = float((re.search(r'z_translation\s*=\s*([-\d.]+)', text) or [0, 0])[1])
    own = rd.skeleton(rd.ao_info(wheel['ao'])['skeleton'], clip)
    lap = max(float(k[-1, 0]) for tr in own['tracks'].values() for k in tr if k is not None)
    when = lambda name: [s0 + float(e['time']) for s0, c in seg for e in events.get(c, []) if e.get('name') == name]
    out = []
    for t0 in when(wheel['on']):
        t1 = min([t for t in when(wheel['off']) if t > t0], default=len(frames) / FPS)
        span = [n for n in range(len(frames)) if t0 - 1e-6 <= n / FPS < t1 - 1e-6 and frames[n][0] != UNDER]
        for n in span:
            parts = rd.parts_of(wheel['ao'], clip, (n / FPS - t0) * FPS % lap)
            name, a, _b = body.span(frames[n][0])
            sk = rd.skeleton(skeleton, name)
            at = boss_model.world(sk, a + frames[n][1])[[b['name'] for b in sk['bones']].index(wheel['bone'])]
            turn = float(np.linalg.norm(root[n] - root[span[0]])) / (wheel['radius'] * size)
            c, s = math.cos(turn), math.sin(turn)      # верх клубка уходит вперёд: вперёд — −y, вверх — −z
            for k, p in enumerate(base):
                q = next((x for x in parts if np.array_equal(x['faces'], p['faces'])), None)
                v = np.zeros((len(maps[k]), 3)) if q is None else q['pos'][maps[k]] + [0.0, 0.0, down]
                v = np.stack([v[:, 0], v[:, 1] * c + v[:, 2] * s, -v[:, 1] * s + v[:, 2] * c], 1) @ at[:3, :3] + at[3, :3]
                P[n][ends[k]:ends[k + 1]] = v * axes * size
        if span:
            out.append((span[0], span[-1]))
    return out


def weapons_of(game, variety):
    extra = []
    for col, bone in (('Weapon1_ItemVisualIdentity', 'R_Weapon'), ('Weapon2_ItemVisualIdentity', 'L_Weapon')):
        for k in variety.get(col) or []:
            obj = game.tables.visual(k).get('AOFile2') or ''
            if obj:
                extra.append((bone, obj))
    return extra


def armour_of(game, variety):
    if variety.get('MonsterArmour') is not None:
        return game.tables.armour(variety['MonsterArmour']).get('ArtString_SMFile') or None
    return None


HELPER_KEYS = {'monster', 'object', 'form', 'told', 'script', 'stances', 'hits', 'parts', 'share', 'zones', 'trail', 'effects', 'size', 'stride', 'walk', 'cloth', 'top', 'pool', 'soar', 'swing', 'shed', 'vanish', 'yaw', 'coat', 'lag', 'springs', 'why'}
THING_KEYS = {'scale', 'look', 'lift'}          # только у вещи арены


def helper_rules(rules, who):
    """Правило помощника who (helpers правила связки) — как у отдельного босса: поля те же, что у связки, и monster — id из расчёта. Удар
    может наносить и вещь арены, а не монстр (шары хранителей реактора пускает машина за краем арены): тогда вместо monster — object, её
    файл .ao, а её удары названы в её hits. Только у вещи (а look — и у form): scale — с каким масштабом она стоит в комнате арены; look — цель камеры
    [вбок, вперёд (−y), высота], когда вещь больше кадра: отстояние тогда — как у босса; lift — на сколько ниже неё пол, если она висит
    над пропастью: пол уходит из кадра, а низ вещи виден. form — у помощника с monster: это не помощник, а сам босс в другом теле (граф
    Жеонор бьётся волком): удары из его hits в расчёте записаны на босса, а движение и рост берутся у этого тела; cell — своя клетка пола, если тело другого роста. Стойка, если своих нет, одна и без имени; её ключ — имя помощника: по нему
    названы файлы его петель."""
    own = rules['helpers'][who]
    unknown = set(own) - HELPER_KEYS - (THING_KEYS if own.get('object') else {'look'} if own.get('form') else set()) - ({'cell'} if own.get('form') or own.get('object') else set())
    if unknown or bool(own.get('monster')) == bool(own.get('object')) or (own.get('object') or own.get('form')) and not own.get('hits') or own.get('object') and own.get('form') or not re.fullmatch(r'[a-z][a-z0-9]*', who):
        raise Refused('правило: у помощника %s нужны monster (или object и hits — у вещи арены; form — тоже с hits) и имя строчными буквами%s' % (
            who, ', а поля %s неизвестны' % ', '.join(sorted(unknown)) if unknown else ''))
    return dict(own, stances=own.get('stances') or [{'key': who, 'act': 'common', 'names': {}}], **({'size': True} if own.get('scale') else {}))


def numberless(page, own, helpers):
    """Приёмы страницы без числа урона (others в расчёте сайта, «Другие приёмы» на странице), которые назвало правило: в hits связки (own)
    или в hits помощника. Карточка у такого приёма есть, а чем он выглядит, по данным не решить: ледяная земля Файи остаётся там, где
    взорвались снаряды другого удара. Поэтому запись даёт только правило, а без неё рамка карточки пустая. Монстр — сам босс
    (у приёмов ручного слоя его нет); приём помощника-монстра отдан ему через scene, как удар с числом."""
    boss, out = next((a['monster'] for a in page['attacks']), None), []
    for o in page.get('others') or ():
        who = [h['monster'] for h in helpers.values() if h.get('monster') and o['key'] in (h.get('hits') or ())]
        if o.get('mate') or not (who or o['key'] in own or any(h.get('object') and o['key'] in h['hits'] for h in helpers.values())):
            continue
        if len(who) > 1:
            raise Refused('правило: приём %s назван у двух помощников' % o['key'])
        pieces = list(o.get('pieces') or ())
        out.append(dict(o, monster=boss or o['monster'], pieces=pieces, **({'scene': {x: who[0] for x in pieces or [o['key']]}} if who else {})))
    return out


def cast_of(game, pages, rules):
    """Чьи удары на страницах связки: {None: игра, где у страниц только удары самого босса, <помощник>: игра, где только его удары}.
    Помощника ставит сцена боя (хвост Пожирателя выходит из-под земли отдельно от головы): тело и действия у него свои, а у удара в
    расчёте есть поле scene — {умение: id помощника}. Искать такое умение у босса нельзя: его там нет либо под тем же именем
    стоит чужое движение. Часть удара, которой в scene нет, — приём босса, что помощника зовёт: предупреждение, а не удар. Показать
    удар этим приёмом может только правило: ключ удара стоит в hits самой связки, и тогда умения помощника в счёт не идут. Удар вещи
    арены, чей ключ стоит и в hits связки, показывают оба: сначала босс, потом вещь (рывок, на который отвечает многогранник). Так же
    делятся удары босса с его другим телом (form): обычный удар бьёт и граф, и волк, прыжок — только волк."""
    helpers = {who: helper_rules(rules, who) for who in rules.get('helpers') or {}}
    names = {h.get('monster') or h['object']: who for who, h in helpers.items()}
    things = {}
    for who, h in helpers.items():
        for key in h['hits'] if h.get('object') or h.get('form') else ():
            things.setdefault(key, []).append(who)
    if len(names) != len(helpers):              # одно тело босса двумя планами: удар с огромным кругом снимают своей, дальней камерой
        body = [h.get('monster') or h['object'] for h in helpers.values()]
        same = [h for h, b in zip(helpers.values(), body) if body.count(b) > 1]
        keys = [k for h in same for k in h.get('hits') or ()]
        if not all(h.get('form') for h in same) or len(keys) != len(set(keys)):
            raise Refused('правило: два помощника с одним monster — только второе тело босса (form), и удары у них разные')
    own = set(rules.get('hits') or {})
    hits = {who: {p: [] for p in pages} for who in [None, *helpers]}
    for p in pages:
        for a in game.calc[p]['attacks'] + numberless(game.calc[p], own, helpers):
            scene = a.get('scene') or {}
            for who in things.get(a['key'], ()):
                hits[who][p].append(dict(a, monster=helpers[who].get('object') or helpers[who]['monster']))
            if a['key'] in things and a['key'] not in own:
                continue
            if not scene or a['key'] in own:
                hits[None][p].append(dict(a, pieces=[x for x in a['pieces'] if x not in scene]) if scene else a)
                continue
            for monster in dict.fromkeys(scene.values()):
                if monster not in names:
                    raise Refused('удар %s наносит помощник %s: правило должно описать его (helpers) или назвать движение самого босса (hits)'
                                  % (a['key'], monster))
                hits[names[monster]][p].append(dict(a, monster=monster, pieces=[x for x in a['pieces'] if scene.get(x) == monster]))
    out = {}
    for who, by_page in hits.items():
        if who and not any(by_page.values()):     # помощник описан, а его ударов в расчёте (ещё) нет — снимать нечего
            continue
        out[who] = copy.copy(game)
        out[who].calc = {p: dict(game.calc[p], attacks=by_page[p]) for p in pages}
        if who and helpers[who].get('object'):
            out[who].mv = dict(game.mv, **{helpers[who]['object']: thing_of(game.files, helpers[who]['object'], helpers[who].get('scale'))})
    return out


def thing_of(files, ao, scale=None):
    """Вещь арены вместо разновидности монстра: файл её модели, действия из одной строки — её покой (default_animation) — и рост."""
    rest = re.search(r'default_animation\s*=\s*"([^"]+)"', files.text(ao))
    return {'Id': None, 'AOFiles': [ao], 'text': 'Idle = "%s"' % (rest.group(1) if rest else 'idle_01'), **({'ModelSizeMultiplier': 100.0 * float(scale)} if scale else {})}


def plan_bundle(game, name, pages, rules):
    """Разбор связки: удары самого босса (plan_body) и helpers — {помощник: такой же разбор его ударов}. Удар, на который у помощника
    нет движения (взрыв, снаряд, земля), решает правило: hits с пустым clips — «без своего движения», а без записи это отказ."""
    cast = cast_of(game, pages, rules)
    plan = plan_body(cast.pop(None), name, pages, rules)
    in_phase(game, pages, plan, 'босса')
    plan['helpers'], taken = {}, {lp['key']: 'босса' for lp in plan['loops']}
    for who, part in cast.items():
        own = helper_rules(rules, who)
        sub = plan_body(part, name, [p for p in pages if part.calc[p]['attacks']], own)
        if sub['variety']['Id'] is None:                       # вещь стоит на арене босса: пыль вокруг неё та же
            sub['variety'] = dict(sub['variety'], _index=beside(plan, sub)['variety']['_index'])
        told = [k for k in sub['silent_keys'] if 'clips' in (own.get('hits') or {}).get(k, {})]
        sub['refused'] += [(k, who, 'у помощника нет движения на этот удар: что показать, решает правило') for k in sub['silent_keys'] if k not in told]
        sub['silent_keys'] = told
        in_phase(game, pages, sub, 'помощника %s' % who)
        for lp in sub['loops']:
            if taken.setdefault(lp['key'], who) != who:
                raise Refused('петля %s есть и у %s, и у помощника %s: его стойке нужен свой ключ' % (lp['key'], taken[lp['key']], who))
        plan['helpers'][who] = sub
    return plan


def beside(plan, thing):
    """При ком стоит вещь арены thing: при теле своей фазы (тень в тумане — при порочном волке, а не при графе), нет такого — при самом боссе."""
    n = thing['stances'][0].get('phase')
    if n is None or n == plan['stances'][0].get('phase'):
        return plan
    return next((h for h in plan['helpers'].values() if h['variety']['Id'] and h['stances'][0].get('phase') == n), plan)


def plan_body(game, name, pages, rules):
    """Разбор ударов одного тела связки: {pages, vids, variety, stances, loops — по порядку стоек и ключей, silent_keys, refused,
    attacks — объединение ударов страниц (ключ — один раз, по порядку страниц), act_text, skin, weapons, charge}.
    Удары страниц — объединение (договор, п. 2): ключ, который есть на нескольких страницах, значит там одно и то же —
    те же части (pieces) в расчёте (другие — только по слову правила, same) и тот же разбор (те же петли или «без своего движения»); вещи стоек, броня, оружие и
    бег (у разбега) — одни на всех страницах. Иначе связку не собрать честно — Refused с причиной."""
    stances = stances_of(rules)
    fixes = hit_fixes(rules, stances)
    if not pages:
        raise Refused('у связки нет страниц')
    union, first_page = [], {}
    for p in pages:
        for a in game.calc[p]['attacks']:
            if a['key'] not in first_page:
                first_page[a['key']] = p
                union.append(a)
                continue
            was = next(x for x in union if x['key'] == a['key'])
            if set(was['pieces']) != set(a['pieces']) and not fixes.get(a['key'], {}).get('same'):
                raise Refused('ключ %s на страницах %s и %s — разные части (pieces): общий ключ должен значить одно и '
                              'то же (один приём — поле same у удара в правиле)' % (a['key'], first_page[a['key']], p))
    extra = set(fixes) - set(first_page)
    if extra:
        raise Refused('правило: ударов %s у связки нет' % ', '.join(sorted(extra)))
    pages_plan, vids = [], []
    for p in pages:
        attacks = game.calc[p]['attacks']
        mons = list(dict.fromkeys(a['monster'] for a in attacks))
        if len(mons) != 1 or mons[0] not in game.mv:
            raise Refused('удары страницы %s — у %d монстров: связка петель — одна модель одного монстра' % (p, len(mons)))
        vids.append(mons[0])
        loops, silent, refused, text = plan_variety(game, mons[0], attacks, stances, fixes)
        attach, riders = {}, {}
        for s in stances:
            if s.get('state'):
                got = state_attachments(game.files, game.mv[mons[0]], s['state'])
                if not got:
                    raise Refused('правило: в состоянии %s сценарий %s ничего не навешивает (AddAttached)'
                                  % (s['state'], mons[0]))
                attach[s['key']] = got
            if s.get('holds'):
                attach[s['key']] = attach.get(s['key'], []) + held_of(game.files, game.mv[mons[0]], s['holds'])
            if s.get('riders'):
                riders[s['key']] = {obj: clip for _bone, obj, clip in boss_model.riders_of(game.files, s['riders'])}
                attach[s['key']] = attach.get(s['key'], []) + [(bone, obj) for bone, obj, _c in boss_model.riders_of(game.files, s['riders'])]
        by_hit = {a['key']: sorted(k for k, lp in loops.items() if a['key'] in lp['hits']) for a in attacks}
        pages_plan.append({'page': p, 'vid': mons[0], 'loops': loops, 'silent': silent, 'refused': refused,
                           'text': text, 'attach': attach, 'by_hit': by_hit,
                           'gear': [armour_of(game, game.mv[mons[0]]), weapons_of(game, game.mv[mons[0]])]})
    first = pages_plan[0]
    loops, silent, refused, seen = {}, [], [], {}
    for pp in pages_plan:
        for what, key in (('вещи стоек', 'attach'), ('броня и оружие', 'gear')):
            if canon(pp[key]) != canon(first[key]):
                raise Refused('%s на страницах %s и %s разные — петли не общие' % (what, first['page'], pp['page']))
        for hit, keys in pp['by_hit'].items():
            if hit in seen and seen[hit][1] != keys:
                raise Refused('удар %s на страницах %s и %s разобран по-разному (петли %s и %s)'
                              % (hit, seen[hit][0], pp['page'], seen[hit][1] or 'нет', keys or 'нет'))
            seen.setdefault(hit, (pp['page'], keys))
        for k, lp in pp['loops'].items():
            if k in loops and canon({x: lp[x] for x in ('stance', 'act', 'seq')}) != canon(
                    {x: loops[k][x] for x in ('stance', 'act', 'seq')}):
                raise Refused('петля %s на страницах связки разная' % k)
            loops.setdefault(k, dict(lp, hits=[]))
            loops[k]['hits'] += [h for h in lp['hits'] if h not in loops[k]['hits']]
            loops[k]['melee'] |= lp['melee']
        silent += [h for h in pp['silent'] if h not in silent]
        refused += [r for r in pp['refused'] if r not in refused]
    charge = charge_speed(game, first['text'], union)
    chained = {lp['seq'][1][0] for lp in loops.values() if len(lp['seq']) > 1}
    if chained and len({movement_speed(pp['text']) for pp in pages_plan}) > 1:
        raise Refused('бег (movement_speed) у страниц связки разный — разбег в петле не общий')
    order = {s['key']: n for n, s in enumerate(stances)}
    ordered = []
    for key in sorted(loops, key=lambda k: (order[loops[k]['stance']], k)):
        lp = dict(loops[key])
        lp['hits'] = [a['key'] for a in union if a['key'] in lp['hits']]
        lp['attach'] = [list(x) for x in first['attach'].get(lp['stance'], [])]
        if riders.get(lp['stance']):
            lp['riders'] = riders[lp['stance']]
        ordered.append(lp)
    skin, weapons = first['gear']
    signs = {}
    for event, clip in sorted((e, c) for e, c in plays_of(game.files, game.mv[first['vid']]) if c):
        signs.setdefault(clip, []).append(event)
    more = {}                                     # новые поля — только у связок, где они есть: прежние не переснимать
    if rules.get('size'):
        sizes = {float(game.mv[v].get('ModelSizeMultiplier') or 100) / 100.0 for v in vids}
        if len(sizes) > 1:
            raise Refused('рост (ModelSizeMultiplier) у страниц связки разный: %s' % ', '.join('%.2f' % x for x in sorted(sizes)))
        more['size'] = sizes.pop()
    if rules.get('stride'):
        if not rules.get('size'):
            raise Refused('правило: stride — путь растёт вместе с ростом, а роста (size) в правиле нет')
        more['stride'] = True
        charge *= more['size']
    wheel = wheel_of(game.files, game.mv[first['vid']])
    if wheel:
        more['wheel'] = wheel
    holds = holds_of(rules)
    if holds:
        more['holds'] = holds
    if rules.get('walk'):
        more['walk'] = walk_of(rules)
    if rules.get('cloth'):
        more['cloth'] = int(rules['cloth'])
    if rules.get('springs'):
        more['springs'] = springs_of(rules)
    if rules.get('coat'):
        more['coat'] = coat_of(rules)
    if rules.get('yaw'):
        more['yaw'] = yaw_of(rules)
    if rules.get('lag'):
        more['lag'] = lag_of(rules)
    if rules.get('cell'):
        more['cell'] = cell_of(rules)
    if rules.get('told'):
        more['told'] = told_of(rules)
    if rules.get('shed'):
        more['shed'] = shed_of(rules)
    hidden = False
    if rules.get('script'):
        events, parts, hidden = script_of(game.files, game.mv[first['vid']], rules)
        for name, got in (('told', events), ('shed', parts)):
            for clip, rows in got.items():
                more.setdefault(name, {}).setdefault(clip, []).extend(rows)
        if hidden and rules.get('vanish'):
            raise Refused('правило: и vanish, и DisableRendering в script — что-то одно')
    if rules.get('vanish'):
        if set(rules['vanish']) != {'line', 'why'} or not rules['vanish']['why']:
            raise Refused('правило: vanish — нужны line и why')
        more['vanish'] = rules['vanish']['line']
    elif hidden:
        more['vanish'] = UNSEEN
    if rules.get('swing'):
        more['swing'] = swing_of(rules)
    if rules.get('top'):
        more['top'] = float(rules['top'])
        if not 0.5 <= more['top'] <= Y_TOP:
            raise Refused('правило: верх поз в кадре (top) — от 0.5 до %s, а не %s' % (Y_TOP, rules['top']))
    if rules.get('soar'):
        more.update({k: got for k, got in (('soar', soar_of(rules)), ('chase', soar_of(rules, 'chase'))) if got})
    if rules.get('look'):
        side, ahead, high, *away = (float(x) for x in rules['look'])         # четвёртое число — своё отстояние: место шире кадра босса
        if away:
            more['away'] = away[0]
        more['look'] = [side, -ahead, high]       # в осях кадра
    if rules.get('lift'):
        more['lift'] = float(rules['lift'])
    late = {k: {n: float(x) for n, x in sorted(v['after'].items())} if isinstance(v['after'], dict) else float(v['after']) for k, v in fixes.items() if v.get('after')}
    if late:
        more['late'] = late
    if ((rules.get('effects') or {}).get('recipe') or 1) > 3:
        more['oval'] = True                       # пятно света тянется к боссу (light_spot); у принятых раньше оно круглое
        if rules.get('pool'):
            more['pool'] = pool_of(rules)
        more['climb'] = True                      # камера поднимается за взлетевшим телом (climb_of)
    if ((rules.get('effects') or {}).get('recipe') or 1) > 4:
        more['sinks'] = True                      # нырок — когда под полом большая часть тела (under_floor)
    return {'name': name, 'pages': list(pages), 'vids': vids, 'variety': game.mv[first['vid']], 'stances': stances,
            'loops': ordered, 'silent_keys': sorted(silent), 'refused': refused, 'attacks': union,
            'act_text': first['text'], 'skin': skin, 'weapons': [list(x) for x in weapons], 'charge': charge,
            'parts': {k: list(v) for k, v in (rules.get('parts') or {}).items()},
            'marks': {k: list(v['events']) for k, v in fixes.items() if v.get('events')},
            'share': rules.get('share', SHARE), 'zones': rules.get('zones') or {}, 'trail': trail_look(rules), 'signs': signs,
            'ribbons': bool(rules.get('effects')) and not rules.get('trail'), **more}      # следы рисуют эффекты по их файлам, а не съёмка


def pool_of(rules):
    """pool правила — {back, front, why}: докуда достаёт пятно света за спиной босса и впереди него, на линии к цели камеры. Нужно удару, что
    ложится вокруг босса: круг под целью камеры оставил бы половину его в темноте."""
    p = rules['pool']
    if set(p) != {'back', 'front', 'why'} or not p['why'] or not min(p['back'], p['front']) > 0:
        raise Refused('правило: pool — нужны back и front (больше нуля) и why')
    return [float(p['back']), float(p['front'])]


def told_of(rules):
    """told правила — {анимация: [{name, time, position, why}]}: события, которых в файле тела нет, а на записи боя они видны: сервер пускает
    снаряды сам. position — место от тела в осях игры (вперёд — −y, вверх — −z)."""
    out = {}
    for clip, events in rules['told'].items():
        for e in events:
            if set(e) - {'name', 'time', 'position', 'why'} or not e.get('name') or not e.get('why') or 'time' not in e or len(e.get('position') or [0] * 3) != 3:
                raise Refused('правило: told %s — нужны name, time и why, а место (position) — три числа' % clip)
            out.setdefault(clip, []).append({'type': 'StandardEventType', 'name': e['name'], 'time': float(e['time']), **({'position': [float(x) for x in e['position']]} if e.get('position') else {})})
    return out


def shed_of(rules):
    """shed правила — {анимация: [{from, to, shapes, why}]}: части тела, которых между двумя мгновениями анимации нет. Мгновение — имя её
    события или секунда; без to — до её конца. Так у колючника пропадает рука, которую он оторвал: события ставят телу состояние, а
    состояние прячет часть сетки (HideMeshSegment в сценарии .ot); какое событие какое состояние ставит, знает только сервер."""
    out = {}
    for clip, rows in rules['shed'].items():
        for r in rows:
            if set(r) - {'from', 'to', 'shapes', 'why'} or 'from' not in r or not r.get('shapes') or not r.get('why'):
                raise Refused('правило: shed %s — нужны from, shapes и why, ещё бывает to' % clip)
            out.setdefault(clip, []).append([r['from'], r.get('to'), sorted(r['shapes'])])
    return out


def script_calls(text):
    """Вызовы тела обработчика сценария по порядку: [(функция, [слова])]. Блок «{ … }» и вложенный вызов остаются словом."""
    out, name = [], re.compile(r'([A-Za-z_]\w*)\s*\(')
    m = name.search(text)
    while m:
        words, word, deep, quoted, i = [], '', 1, False, m.end()
        while deep:
            if i >= len(text):
                raise Refused('сценарий: у %s не закрыта скобка' % m.group(1))
            c = text[i]
            i += 1
            quoted ^= c == "'"
            if not quoted:
                deep += {'(': 1, '{': 1, ')': -1, '}': -1}.get(c, 0)
                if not deep:
                    break
                if c == ',' and deep == 1:
                    words.append(word.strip())
                    word = ''
                    continue
            word += c
        out.append((m.group(1), words + [word.strip()] if words or word.strip() else []))
        m = name.search(text, i)
    return out


def script_body(texts, name):
    """Тело обработчика или функции сценария «name = { … }» — из первого файла, где оно есть: свой файл монстра раньше наследуемых."""
    for text in texts:
        m = re.search(r'(?<!\w)%s\s*=\s*\{' % re.escape(name), text)
        if m:
            deep, end = 1, m.end()
            while deep and end < len(text):
                deep += {'{': 1, '}': -1}.get(text[end], 0)
                end += 1
            return text[m.end():end - 1]
    return None


UNSEEN = 'сценарий: тела не видно'                    # величина, которой script ведёт DisableRendering
SILENT_CALLS = set("""PlayTextAudio QueueTextAudio PlayCharacterAudioEvent SetAudioParam SetGlobalAudioParam SetRangeCheckingForGlobalAudioParams
    DisableAnimationSounds EnableAnimationSounds RemoveCollidability MakeCollidable EnableTargetable DisableTargetable EnableHighlighting
    DisableHighlighting SetStaticLifeBarVisibilty ShowAllMeshColliders HideAllMeshColliders UpdateBoundingBox SetTickWhileSimulationFrozen
    EnableProjectileAttaching ShowMinimapIcon HideMinimapIcon""".split())      # на картинке не видны


def script_of(files, variety, rules):
    """script правила — {анимация: [{at, do, why}]}: что сценарий монстра (.ot) делает с телом в бою. do — имя обработчика
    («on_or_create_state_screeching_1») или функции («tele_out»): какое состояние событие ставит и когда зовётся функция, знает только
    сервер, а что при этом видно, написано в сценарии; или сам вызов («DisableRendering()»), когда босса уносит сервер. at — событие этой анимации или её секунда. Вещи, эффект-паки, свет и объекты
    становятся событиями анимации (told), части тела — shed, «не видно» — величиной UNSEEN. Вещь и пак живут до обработчика, который их
    снимает, или до конца анимации. Условие и всякий незнакомый вызов — отказ: молча пропущенный был бы дырой в петле.
    -> (события, части, есть ли «не видно»)"""
    texts, raw = scenario(files, variety), Body(files, variety['AOFiles'][0]).raw
    told, shed, hidden = {}, {}, False
    for clip, rows in rules['script'].items():
        did = []

        def play(name, t, deep=0):
            body = script_body(texts, name)
            if body is None or deep > 8:
                raise Refused('правило: script %s — %s в сценарии нет' % (clip, name))
            step(script_calls(body), t, deep + 1)

        def step(calls, t, deep):
            for fn, words in calls:
                if fn == 'Delay' and len(words) == 2:
                    step(script_calls(words[1]), t + float(words[0]), deep)
                elif fn == 'Do' and len(words) == 1:
                    step(script_calls(words[0]), t, deep)
                elif fn == 'Call' and len(words) == 1:
                    play(words[0], t, deep)
                elif fn in SCRIPT:
                    did.append((t, fn, words))
                elif fn not in SILENT_CALLS:
                    raise Refused('правило: script %s — в сценарии %s(%s), такого ещё не было' % (clip, fn, ', '.join(words)[:60]))
        for r in rows:
            if set(r) != {'at', 'do', 'why'} or not r['do'] or not r['why']:
                raise Refused('правило: script %s — нужны at, do и why' % clip)
            t = r['at']
            if isinstance(t, str):
                t = min([float(e.get('time') or 0.0) for e in raw.get(clip, []) if e.get('name') == t] or [None], key=lambda x: x or 0.0)
                if t is None:
                    raise Refused('правило: script %s — события %s в ней нет' % (clip, r['at']))
            if '(' in r['do']:
                step(script_calls(r['do']), float(t), 0)
            else:
                play(r['do'], float(t))
        did.sort(key=lambda x: x[0])
        events, parts, since, seen = [], [], {}, []

        def put(key, e):
            events.append(e)
            since[key] = e

        def drop(keys, t):
            for key in keys:
                e = since.pop(key, None)
                if e is not None:
                    e['end_time'] = min(e.get('end_time', float('inf')), t)
        for t, fn, words in did:
            what = [w.strip("'") for w in words]
            if fn == 'AddEffectPack' and len(what) in (1, 2):
                put(('пак', what[0]), dict({'type': 'EffectPackEventType', 'time': t, 'filename': what[0]}, **({'end_time': t + float(what[1])} if what[1:] and float(what[1]) else {})))
            elif fn == 'RemoveEffectPack':
                drop([('пак', what[0])], t)
            elif fn == 'AddAttached' and len(what) > 1 and all(float(x) == 1.0 for x in what[2:]):
                put(('вещь', what[1], what[0]), {'type': 'AttachedAnimatedObjectEventType', 'time': t, 'filename': what[0], 'from': {'parent_bone': what[1]}})
            elif fn == 'RemoveAttachedObjectFromBones':
                drop([k for k in since if k[0] == 'вещь' and k[1] in what], t)
            elif fn == 'SetLightState':
                events.append({'type': 'LightStateEventType', 'time': t, 'end_time': t + float((what + ['0'])[1]), 'state_name': what[0]})
            elif fn == 'PlayEffect' and len(what) == 1:
                events.append({'type': 'AnimatedObjectEventType', 'time': t, 'ao_type': what[0]})
            elif fn in ('DisableRendering', 'EnableRendering'):
                seen.append((t, float(fn == 'DisableRendering')))
            elif fn in ('HideMeshSegment', 'HideMeshSegments'):
                parts.append([t, None, sorted(x.strip() for w in what for x in w.split('|'))])
            elif fn in ('ShowMeshSegment', 'ShowMeshSegments'):
                back = {x.strip() for w in what for x in w.split('|')}
                for row in [p for p in parts if p[1] is None and set(p[2]) & back]:
                    if set(row[2]) - back:                             # вернулась не вся: остальное ждёт дальше
                        parts.append([row[0], None, sorted(set(row[2]) - back)])
                    row[1:] = [t, sorted(set(row[2]) & back)]
            else:
                raise Refused('правило: script %s — в сценарии %s(%s), такого ещё не было' % (clip, fn, ', '.join(words)[:60]))
        if any(v for _t, v in seen):
            hidden, line, was = True, [(0.0, 0.0)], 0.0
            for t, v in seen:
                line += [(max(t - 1e-4, line[-1][0]), was), (t, v)]
                was = v
            events.append({'type': 'TimelineParameterEventType', 'name': UNSEEN, 'time': 0.0, 'auto_reset': not was,
                           'curve': '%d %s' % (len(line), ' '.join('%.4f %g Linear' % p for p in line))})
        for e in events:                                               # без конца — до конца анимации: иначе вещь на кости не поехала бы с ней
            if e['type'] == 'AttachedAnimatedObjectEventType':
                e.setdefault('end_time', 1e6)
        if events:
            told[clip] = events
        if parts:
            shed[clip] = parts
    return told, shed, hidden


SCRIPT = {'AddEffectPack', 'RemoveEffectPack', 'AddAttached', 'RemoveAttachedObjectFromBones', 'SetLightState', 'PlayEffect', 'DisableRendering',
          'EnableRendering', 'HideMeshSegment', 'HideMeshSegments', 'ShowMeshSegment', 'ShowMeshSegments'}


def shed_points(rows, parts, maps, events, frames):
    """[(кадры, точки)] — каких точек тела в каких кадрах нет. rows — shed одной связки, frames — [(анимация, секунда её) | None],
    events — {анимация: её события}. Мгновения или части с таким именем нет — отказ: опечатка тихо оставила бы руку на месте."""
    def when(clip, at):
        if not isinstance(at, str):
            return float(at)
        t = [float(e.get('time') or 0.0) for e in events.get(clip, []) if e.get('name') == at]
        if not t:
            raise Refused('правило: shed %s — события %s в ней нет' % (clip, at))
        return min(t)
    ends = np.cumsum([0] + [len(m) for m in maps])
    out = []
    for clip, own in rows.items():
        for a, b, shapes in own:
            lost = set(shapes) - {p.get('shape') for p in parts}
            if lost:
                raise Refused('правило: shed %s — частей %s у тела нет, есть %s' % (clip, sorted(lost), sorted({p.get('shape') or '?' for p in parts})))
            t0, t1 = when(clip, a), when(clip, b) if b is not None else float('inf')
            if t1 <= t0:
                raise Refused('правило: shed %s — конец раньше начала' % clip)
            out.append((np.array([f is not None and f[0] == clip and t0 - 1e-6 <= f[1] < t1 - 1e-6 for f in frames], bool),
                        np.concatenate([np.arange(ends[k], ends[k + 1]) for k, p in enumerate(parts) if p.get('shape') in shapes])))
    return out


def soar_of(rules, kind='at'):
    """soar правила: {at: {анимация: высота}, why} — в этой анимации босс улетает за кадр: кадры, где он выше, камеру связки не решают, и
    подниматься за ним она не станет (soars). chase: {анимация: высота} — высокий взлёт, за которым камера поднимается (climb_of): общего
    кадра он тоже не держит, иначе ради доли секунды босс был бы мельче во всех петлях."""
    own = rules['soar']
    if set(own) - {'at', 'chase', 'why'} or not own.get('why') or not (own.get('at') or own.get('chase')) or min(float(v) for k in ('at', 'chase') for v in (own.get(k) or {}).values()) <= 0:
        raise Refused('правило: soar — нужны why и at или chase: {анимация: высота}')
    return {k: float(v) for k, v in (own.get(kind) or {}).items()}


def coat_of(rules):
    """coat правила — материалы тела (boss_coat): 1 или {tint: [{material, times: [к, з, с], why}]} — во сколько раз светлее цвет материала,
    чьё имя кончается на material: то, чего съёмка не умеет (слои меха FurV2 ловят свет, и ворот Жеонора на записи втрое светлее)."""
    own = rules['coat']
    if own == 1:
        return 1
    rows = own.get('tint') or [] if isinstance(own, dict) and own and set(own) <= {'tint', 'shade'} else None
    dark = own.get('shade') if rows is not None else None
    if rows is None or any(set(r) != {'material', 'times', 'why'} or not r['why'] or len(r['times']) != 3 for r in rows) or dark is not None and (
            set(dark) != {'times', 'why'} or not dark['why'] or not 0.0 < float(dark['times']) <= 1.0):
        raise Refused('правило: coat — 1 или {tint: [{material, times (три числа), why}], shade: {times (0…1), why}}')
    return {**{r['material']: [float(x) for x in r['times']] for r in rows}, **({'shade': float(dark['times'])} if dark else {})}


def lag_of(rules):
    """lag правила — {seconds, at?: {анимация: секунд}, why}: камера едет за боссом не вплотную, а сглаженно: столько секунд — ширина окна. Вплотную
    прыжок не виден: зверь стоит в кадре, а под ним дёргается пол. at — другое окно одному движению: быстрый рывок с широким окном выходит за край."""
    own = rules['lag']
    every = [own.get('seconds'), *(own.get('at') or {}).values()]
    if not {'seconds', 'why'} <= set(own) <= {'seconds', 'at', 'why'} or not own['why'] or not all(0.1 <= float(x) <= 3.0 for x in every):
        raise Refused('правило: lag — нужны seconds (0,1…3), why и, если надо, at {анимация: секунд}')
    return {'': float(own['seconds']), **{c: float(x) for c, x in (own.get('at') or {}).items()}}


def lag_in(plan, loop):
    """Окно камеры у этой петли, с; нет поля lag — None."""
    own = plan.get('lag')
    return min((own[c] for c, _r in loop['seq'] if c in own), default=own['']) if own else None


def lagged(root, seconds):
    """Путь камеры по кадрам: путь тела root, сглаженный окном Ханна; петля идёт по кругу, и следующий круг начинается там, где кончился этот."""
    w, n = max(1, round(seconds * FPS / 2)), len(root)
    lap = root[-1] - root[0] + (root[-1] - root[-2] if n > 1 else 0)
    bell = np.hanning(2 * w + 3)[1:-1]
    far = np.array([root[k % n] + lap * (k // n) for k in range(-w, n + w)])
    return np.array([(bell[:, None] * far[i:i + 2 * w + 1]).sum(0) for i in range(n)]) / bell.sum()


def cell_of(rules):
    """cell правила — {size, why}: размер, по которому расчерчен пол, единиц. Обычно это размер самого босса в его ударах, и у всех планов
    связки он один. Когда удар уходит из общего плана в свой, размер меняется, а с ним клетка пола у всех остальных петель: чтобы не переснимать их
    из-за одной сетки, правило держит прежнюю."""
    own = rules['cell']
    if set(own) != {'size', 'why'} or not own['why'] or not float(own['size']) > 0:
        raise Refused('правило: cell — нужны size (единиц) и why')
    return float(own['size'])


def yaw_of(rules):
    """yaw правила — {turn, why}: поворот камеры связки, градусы. Обычный — YAW (200): босс смотрит почти в камеру, и удар летит на зрителя.
    Длинного зверя так видно только с морды: у волка Жеонора от 460 длины оставалась треть. Ему камеру ставят сбоку."""
    own = rules['yaw']
    if set(own) != {'turn', 'why'} or not own['why'] or not 0.0 <= float(own['turn']) < 360.0:
        raise Refused('правило: yaw — нужны turn (градусы, 0…360) и why')
    return float(own['turn'])


def swing_of(rules):
    """swing правила — {at: {анимация: [[секунда, градусов], …]}, why}: босс ведёт удар за героем и поворачивается сам — делает это сервер, в файле
    движения поворота нет, он снят с записи боя. Градусы — от «вперёд» (−y) к +x, между узлами ровно. Узел [секунда, градусов, x, y] —
    ещё и куда сервер к этому мигу перенёс босса от места, где движение началось: «дыхание дракона» химеры летит за героем (glides_of)."""
    own = rules['swing']
    if set(own) != {'at', 'why'} or not own['why'] or not own['at'] or any(len(w) < 2 or {len(x) for x in w} not in ({2}, {4}) or [x[0] for x in w] != sorted({x[0] for x in w}) for w in own['at'].values()):
        raise Refused('правило: swing — нужны at {анимация: [[секунда, градусов] или [секунда, градусов, x, y], …]} и why')
    return {c: [[float(x) for x in node] for node in w] for c, w in own['at'].items()}


def swung(sk, nodes):
    """Скелет, чья анимация ещё и поворачивается вокруг отвесной оси (swing_of): ключи корня — через каждые полкадра."""
    long = max((float(k[-1, 0]) for tr in sk['tracks'].values() for k in tr if k is not None and len(k)), default=0.0)
    at, (t, deg) = np.arange(0.0, long + 0.25, 0.5), np.array(nodes, float)[:, :2].T
    a = np.radians(np.interp(at / FPS, t, deg))
    s, c, tracks = np.sin(a / 2), np.cos(a / 2), dict(sk['tracks'])
    for i, up in enumerate(sk['parents']):
        if up >= 0:
            continue
        size, turn, place = tracks.get(i) or (None, None, None)
        if turn is None:
            raise Refused('правило: swing — у корня скелета нет ключей поворота')
        x, y, z, w = np.array([smooth(turn, n, 4) for n in at]).T
        px, py, pz = np.array([smooth(place, n, 3) if place is not None else sk['bones'][i]['m'][3, :3] for n in at]).T
        rows = lambda *v: np.stack([at, *v], 1).astype(np.float32)
        tracks[i] = (size, rows(c * x - s * y, c * y + s * x, c * z + s * w, c * w - s * z),
                     rows(np.cos(a) * px - np.sin(a) * py, np.sin(a) * px + np.cos(a) * py, pz))
    return dict(sk, tracks=tracks)


def swing_on(rd, skeleton, plan, loop, body):
    """Дальше этот читатель отдаёт анимации петли с поворотом из правила (plan swing)."""
    for name in dict.fromkeys(body.span(c)[0] for c, _r in loop['seq'] if c != UNDER):
        if name in (plan.get('swing') or {}):
            rd.put(skeleton, name, swung(rd.skeleton(skeleton, name), plan['swing'][name]))


def facing(plan, body, seg, t):
    """На сколько градусов босс повёрнут в миг t петли."""
    s0, clip = next((x for x in reversed(seg) if x[0] <= t + 1e-9), seg[0])
    if clip == UNDER:
        return 0.0
    name, a, _b = body.span(clip)
    nodes = (plan.get('swing') or {}).get(name)
    return float(np.interp(a / FPS + max(t - s0, 0.0), *np.array(nodes, float)[:, :2].T)) if nodes else turned(name)[1]


def glides_of(plan, body, clips):
    """Куда сервер переносит босса в отрезках clips, пока идёт движение (swing с местами): {отрезок: [(с, по, [dx, dy, 0])]} от его начала."""
    out = {}
    for clip in clips:
        name, a, _b = body.span(clip)
        w = [x for x in (plan.get('swing') or {}).get(name) or [] if len(x) > 2]
        out[clip] = [(p[0] - a / FPS, q[0] - a / FPS, np.array([q[2] - p[2], q[3] - p[3], 0.0])) for p, q in zip(w, w[1:])]
    return out


def holds_of(rules):
    """Места ударов из effects.places, которые обязан видеть кадр (hold — радиус на полу): [[x, y, радиус]] от босса, вперёд — −y."""
    places = (rules.get('effects') or {}).get('places') or {}
    return [[float(x[0]), float(x[1]), float(p['hold'])] for _n, p in sorted(places.items()) if p.get('hold') for x in p['at']]


def trail_look(rules):
    """Вид следов связки из правила: trail {mask — текстура следа из .trl игры (вдоль — возраст куска, поперёк — ширина
    ленты), power — степень (Alpha Power материала), color — цвет 0…1, strength — непрозрачность}; нет поля — общий
    светлый след (ворона)."""
    t = rules.get('trail')
    if t is None:
        return None
    unknown = set(t) - {'mask', 'power', 'color', 'strength', 'why'}
    if unknown or not t.get('mask') or len(t.get('color') or ()) != 3:
        raise Refused('правило: trail — нужны mask и color из трёх чисел%s' % (
            ', а поля %s неизвестны' % ', '.join(sorted(unknown)) if unknown else ''))
    return {'mask': t['mask'], 'power': float(t.get('power', 1.0)), 'color': [float(x) for x in t['color']],
            'strength': float(t.get('strength', 0.75))}


def trail_of(plan, body, loop):
    """Вид следов этой петли: правило связки, если в её анимациях есть следы, иначе None."""
    if not plan.get('trail'):
        return None
    clips = [c for c, _r in loop['seq'] if c != UNDER]
    return plan['trail'] if any(e.get('type') == 'TrailsEffectEventType' for c in clips for e in body.events(c)) else None


# ---------- события анимаций тела (.ao)

def ao_events(text):
    """События анимаций файла .ao: {анимация: [событие JSON игры]} — все списки animations = '[…]' по порядку файла."""
    out = {}
    for m in re.finditer(r"animations\s*=\s*'(\[.*?\])'", text, re.S):
        try:
            arr = json.loads(m.group(1))
        except ValueError:
            continue
        for a in arr:
            if not isinstance(a, dict) or not a.get('name'):
                continue
            for e in a.get('events') or []:
                if isinstance(e, dict) and isinstance(e.get('bone_groups'), list):        # одно событие на несколько групп костей
                    out.setdefault(a['name'], []).extend(dict({k: v for k, v in e.items() if k != 'bone_groups'}, bone_group=g) for g in e['bone_groups'])
                elif isinstance(e, dict):
                    out.setdefault(a['name'], []).append(e)
            out.setdefault(a['name'], [])
    return out


def bone_groups(text):
    """Группы костей тела: {имя: [кости]} — «bone_group = "<имя> true|false <кости>"» (следы взмахов идут по ним)."""
    return {g: names.split() for g, names in re.findall(r'bone_group = "(\S+) (?:true|false) ([^"]+)"', text)}


def skin_groups(files, ao):
    """Группы костей, записанные в самой сетке тела (.sm, блок BoneGroups): {имя: [кости]}. События эффектов называют и их, хотя в .ao
    таких нет: у Раздутого омерзения там ни головы, ни лап."""
    out = {}
    for path in [p for text in ao_chain(files, ao) for p in re.findall(r'^\s*skin\s*=\s*"([^"]+\.sm)"', text, re.M)]:
        for name, bones in _bone_rows(files.text(path)):
            out.setdefault(name, bones)
    return out


def _bone_rows(text):
    """Строки блока BoneGroups: [(имя, [кости])]; блок одинаков у сетки (.sm) и у разметки скелета (.amd)."""
    rows = text.splitlines()
    first = next((i for i, r in enumerate(rows) if re.fullmatch(r'BoneGroups \d+\s*', r)), None)
    named = [re.findall(r'"([^"]+)"', row) for row in rows[first + 1:first + 1 + int(rows[first].split()[1])]] if first is not None else []
    return [(name, bones) for name, *bones in named]


def rig_groups(files, ao):
    """Группы костей из разметки скелета — файла .amd рядом с .ast: {имя: [кости]}. У Отделителя Предтеч сетка своя и без групп
    (BoneGroups 0), а «grp_head» и «grp_segment_…» из его событий записаны только здесь; игра их знает — на записи боя искры
    выхода летят от второго и первого сегмента в свои моменты."""
    rigs = [p for text in ao_chain(files, ao) for p in re.findall(r'^\s*skeleton\s*=\s*"([^"]+)\.ast"', text, re.M)]
    try:
        return dict(_bone_rows(files.text(rigs[-1] + '.amd'))) if rigs else {}
    except KeyError:
        return {}


def ao_chain(files, path, seen=None):
    """Тексты .ao от дальнего предка до самого файла (extends): события, отрезки и группы костей предка — тоже его."""
    seen = set() if seen is None else seen
    if path.lower() in seen:
        return []
    seen.add(path.lower())
    try:
        text = files.text(path)
    except KeyError:
        return []
    out = []
    for base in re.findall(r'^\s*extends\s+"([^"]+)"', re.sub(r"'\[.*?\]'", "''", text, flags=re.S), re.M):
        if base.lower() not in ('metadata/parent', 'metadata/fmtparent', 'nothing'):
            out += ao_chain(files, base if base.lower().endswith('.ao') else base + '.ao', seen)
    return out + [text]


def ao_views(text):
    """Отрезки анимаций .ao (view_of): {имя: (анимация, с, по | None — мс, {типы событий, которых у отрезка нет})}."""
    out = {}
    flat = re.sub(r"'\[.*?\]'", "''", text, flags=re.S)
    for m in re.finditer(r'view_of\s*=\s*"([^"]+)"((?:\s*view_(?!of\b)\w+\s*=\s*(?:"[^"]*"|[^\s"]+))*)', flat):
        props = {}
        for k, v in re.findall(r'view_(\w+)\s*=\s*("[^"]*"|[^\s"]+)', m.group(2)):
            props.setdefault(k, []).append(v.strip('"'))
        if props.get('name'):
            out[props['name'][0]] = (m.group(1), float((props.get('begin') or [0])[0]),
                                     float(props['end'][0]) if props.get('end') else None,
                                     {x if x.endswith('Type') else x + 'Type' for x in props.get('exclude_event') or []})
    return out


def ao_melee(text):
    """Окна урона ударов в упор (melee_data → damage_patterns → key_frames): {анимация: [(начало, конец) — доли её
    длины]}. Урон идёт от первого ключа (область ещё пустая) до последнего (вся)."""
    out = {}
    for m in re.finditer(r"animations\s*=\s*'(\[.*?\])'", text, re.S):
        try:
            arr = json.loads(m.group(1))
        except ValueError:
            continue
        for a in arr:
            for p in ((a.get('melee_data') or {}).get('damage_patterns') or []) if isinstance(a, dict) else []:
                if p.get('key_frames'):
                    out.setdefault(a.get('name'), []).append((float(p['key_frames'][0][0]), float(p['key_frames'][-1][0])))
    return out


class Body:
    """Анимации тела связки с тем, что наследует его .ao: события, окна урона, группы костей и отрезки — view_of игры и
    parts правила ({имя: [анимация или отрезок, с, по | null] — секунды}). Имя в цепочке петли — анимация скелета,
    отрезок или «_under»."""

    def __init__(self, files, ao, parts=None, told=None):
        self.raw, self.melee, self.groups, self.views = {}, {}, {}, {}
        for text in ao_chain(files, ao):
            for clip, evs in ao_events(text).items():
                have = self.raw.setdefault(clip, [])
                have += [e for e in evs if e not in have] if have else evs
            for clip, w in ao_melee(text).items():
                have = self.melee.setdefault(clip, [])
                have += [x for x in w if x not in have]
            self.groups.update(bone_groups(text))
            for name, (clip, t0, t1, skip) in ao_views(text).items():
                self.views[name] = (clip, t0 * FPS / 1000.0, None if t1 is None else t1 * FPS / 1000.0, skip)
        for clip, evs in (told or {}).items():
            self.raw[clip] = self.raw.get(clip, []) + evs
        self.parts = {}
        for name, (clip, t0, t1) in (parts or {}).items():
            if turned(clip)[1]:                      # то же движение после разворота: события и окна урона — его же
                self.raw[clip], self.melee[clip] = self.raw.get(turned(clip)[0], []), self.melee.get(turned(clip)[0], [])
            base, shift, end, skip = self.views.get(clip) or (clip, 0.0, None, set())
            self.views[name] = (base, shift + (t0 or 0.0) * FPS, end if t1 is None else shift + t1 * FPS, skip)
            self.parts[name] = [clip, t0, t1]

    def span(self, clip):
        """Имя -> (анимация скелета, с кадра, по кадр | None — до конца)."""
        return self.views[clip][:3] if clip in self.views else (clip, 0.0, None)

    def names(self, seq):
        """Имена цепочки и анимации скелета, из которых они взяты (для отпечатка .ao)."""
        clips = {c for c, _r in seq if c != UNDER}
        return clips | {self.span(c)[0] for c in clips}

    def events(self, clip):
        """События имени, время — от его начала, с: у отрезка — события его анимации в его окне (без исключённых)
        и свои. Исключённое (view_exclude_event) — только у основы: свои события того же вида отрезок потому и записывает, что они
        ВМЕСТО её событий (удар Яманры на первой арене — другие вспышки на полу)."""
        if clip not in self.views:
            return self.raw.get(clip, [])
        base, a, b, skip = self.views[clip]
        lo, hi = a / FPS, float('inf') if b is None else b / FPS
        out = []
        for e in self.raw.get(base, []):
            t = float(e.get('time', 0.0))
            if e.get('type') in skip or not lo <= t < hi:
                continue
            e = dict(e, time=t - lo)
            if 'end_time' in e:
                e['end_time'] = min(float(e['end_time']), hi) - lo
            out.append(e)
        return out + self.raw.get(clip, [])

    def gone(self, line, spans, times):
        """Не видно ли тела в каждом кадре петли: игра прячет его, пока величина line больше половины
        (HideFirstPassUsingTimelineParameter эффект-пака). Величина с «auto_reset»: false держится и в следующих анимациях, пока её не
        сменит своя. spans — [(анимация скелета, с кадра, по) | None], times — время кадра от начала имени."""
        out, keep = [], 0.0
        for n, (s, t) in enumerate(zip(spans, times)):
            now = self._line_at(line, s[0], s[1] + t) if line and s else None
            out.append((keep if now is None else now[0]) > 0.5)
            if now and (n + 1 == len(times) or times[n + 1] == 0.0):
                keep = 0.0 if now[1] else self._line_at(line, s[0], 1e9)[0]
        return np.array(out, bool)

    def _line_at(self, line, clip, t):
        """(значение величины line в кадре t анимации clip, сбросится ли она с её концом) или None — эта анимация её не трогает."""
        for e in self.raw.get(clip, []):
            if e.get('type') == 'TimelineParameterEventType' and e.get('name') == line:
                w, pts, i = e['curve'].split(), [], 1
                while i + 2 < len(w):
                    pts.append((float(w[i]), float(w[i + 1])))
                    i += 3 + {'Custom': 2, 'CustomSmooth': 1}.get(w[i + 2], 0)           # за словом — свои наклоны
                return float(np.interp(t / FPS - float(e.get('time') or 0.0), *zip(*pts))), e.get('auto_reset') is not False
        return None

    def windows(self, clip, full):
        """Мгновения попадания ударов в упор от начала имени, с: середина окна урона, но не позже WINDOW от его начала.
        full — длина анимации скелета в кадрах."""
        base, a, b = self.span(clip)
        ts = [t0 * full / FPS + min((t1 - t0) * full / FPS / 2, WINDOW) for t0, t1 in self.melee.get(base, [])]
        return [round(t - a / FPS, 3) for t in ts if a / FPS <= t and (b is None or t < b / FPS)]


def is_hit(name):
    return name in HIT_NAMES or name.startswith('geotrigger')


def frame_list(lengths, seq):
    """[(анимация, время в кадрах)] подряд для цепочки [(анимация, повторы)]; у одиночной петли последний кадр не
    повторяет первый, у цепочки последняя анимация доигрывает свой последний кадр."""
    out = []
    for n, (clip, rep) in enumerate(seq):
        last = n == len(seq) - 1
        for _r in range(rep):
            stop = lengths[clip] + (1 if (last and len(seq) > 1) else 0)
            out += [(clip, float(t)) for t in range(0, int(stop))]
    return out


def hit_moments(seq, lengths, events, windows=None, names=None):
    """Моменты попадания от начала петли, с: события попадания каждой анимации цепочки (в её длине), ближе 0,15 с —
    одно; по три знака. windows — {анимация: [мгновения окон урона]}: окно, у которого рядом (ближе 0,15 с) есть
    событие попадания, — оно же. names — считать попаданиями только события с этими именами (поправка правила)."""
    out, at = [], 0
    for n, (clip, rep) in enumerate(seq):
        last = n == len(seq) - 1
        for _r in range(rep):
            k = lengths[clip] + (1 if (last and len(seq) > 1) else 0)
            mine = []
            for e in events.get(clip, []):
                t = round(float(e.get('time', 0.0)), 3)
                name = e.get('name') or ''
                if (name in names if names else is_hit(name)) and t * FPS < k:
                    mine.append(t)
            mine += [t for t in (() if names else (windows or {}).get(clip, []))
                     if t * FPS < k and all(abs(t - x) >= HIT_MERGE for x in mine)]
            out += [at / FPS + t for t in mine]
            at += k
    merged = []
    for t in sorted(out):
        if not merged or t - merged[-1] >= HIT_MERGE - 0.002:      # игра ставит события и ровно через 0,15 с
            merged.append(t)
    return [round(t, 3) for t in merged]


class Motion:
    """Перемещение тела в петле: записи MoveEventType анимаций, разбег (скорость бега на анимацию), наскок (отрыв и
    касание), рост общей стойки и подкоп (dives — [(с, по)] петли, когда тела нет над полом: ставит выгрузка). stride — во
    сколько раз путь записей растёт: игра умножает его на рост босса. По записи боя рывок Арбитра пепла (130 %, в файле 500)
    длиной 670–700, а у Отделителя (300 %) стоящие лапы едут назад ровно втрое быстрее записи — без множителя он скользил бы."""

    def __init__(self, events, charge=None, height=0.0, stride=1.0):
        self.moves = {}
        self.leaps = {}
        for clip, evs in events.items():
            for e in evs:
                if e.get('type') == 'MoveEventType' and e.get('position'):
                    t0 = float(e['time'])
                    self.moves.setdefault(clip, []).append((t0, float(e.get('end_time', t0)),
                                                            np.array(e['position'], dtype=np.float64) * stride))
            names = {}
            for e in evs:
                if e.get('name') in ('leave_ground', 'hit_ground'):
                    names[e['name']] = round(float(e['time']), 3)
            if 'leave_ground' in names and 'hit_ground' in names and names['hit_ground'] > names['leave_ground']:
                self.leaps[clip] = (names['leave_ground'], names['hit_ground'])
        self.charge = charge or {}
        self.height = height
        self.dives = []

    def root_at(self, seg, T):
        """Сдвиг тела (оси Blender) в мгновение T петли: записи перемещения — линейно по своему окну; бег разбега — со
        скоростью charge; наскок — LEAP_SHARE роста между отрывом и касанием; подкоп — столько же, пока тела не видно
        (плавно). Вперёд — −y игры (туда смотрит модель)."""
        off = np.zeros(3)
        ends = [s for s, _c in seg[1:]] + [float('inf')]
        for (s0, clip), s1 in zip(seg, ends):
            for t0, t1, pos in self.moves.get(clip, []):
                a, b = s0 + t0, s0 + t1
                k = 1.0 if T >= b else 0.0 if T <= a else (T - a) / max(b - a, 1e-6)
                off += pos * k
            if clip in self.charge and T > s0:
                off += np.array([0.0, -1.0, 0.0]) * self.charge[clip] * (min(T, s1) - s0)
            span = self.leaps.get(clip)
            if span and self.height > 0:
                a, b = s0 + span[0], s0 + span[1]
                k = 1.0 if T >= b else 0.0 if T <= a else (T - a) / (b - a)
                off += np.array([0.0, -1.0, 0.0]) * LEAP_SHARE * self.height * k
        for a, b in self.dives:
            k = 1.0 if T >= b else 0.0 if T <= a else (T - a) / (b - a)
            off += np.array([0.0, -1.0, 0.0]) * LEAP_SHARE * self.height * (k * k * (3 - 2 * k))
        return off * [1, -1, -1]


# ---------- связки страниц (bundles.json)

def model_tree(reader, ao, seen=None, depth=0, skin_sm=None):
    """Из чего собирается модель .ao (без поз): сетки (у тела с бронёй — сетка брони) и их материалы с цветными
    текстурами, подмены материалов частей, части, которые не рисуются (.ao прячет, сценарий не показывает), навесные
    вещи (их модели — так же), неподвижная сетка. Имени самого .ao здесь нет: он только обёртка, и одну модель босса
    акта и босса карт игра держит в двух таких файлах; по имени названа лишь вещь без сетки — свет, частицы (thing)."""
    seen = set() if seen is None else seen
    if ao.lower() in seen:
        return {'loop': True}
    seen.add(ao.lower())
    info = reader.ao_info(ao)
    drawn = [skin_sm] if skin_sm else info['skins']
    attach = []
    for bone, obj in info['attach']:
        attach.append([bone, model_tree(reader, obj, seen, depth + 1) if obj.lower().endswith('.ao') else obj])
    out = {'skins': [sm_tree(reader, sm) for sm in drawn], 'fixed': info['fixed'],
           'shape_mats': {k: [m, reader.colour_texture(m)] for k, m in sorted(info['shape_mats'].items())},
           'hidden': {sm: sorted(reader.hidden_of(info, sm, depth)) for sm in drawn}, 'attach': attach}
    if not drawn and not info['fixed'] and not attach:
        out['thing'] = ao.lower()
    return out


def sm_tree(reader, sm):
    try:
        smd_path, mats, _box = reader.sm_info(sm)
    except (KeyError, AttributeError):
        return {'sm': sm, 'missing': True}
    return {'sm': sm, 'smd': smd_path, 'mats': [[m, n, reader.colour_texture(m), reader.material_kind(m)] for m, n in mats]}


def combat_stance(files, variety):
    """Стойка в бою, как её берут картинки боссов: Idle общего блока первого файла действий разновидности, где она
    есть, — {idle, subs (держимые вещи и их анимации), append (добавочный слой)} или None."""
    for act in variety.get('ACTFiles') or []:
        try:
            idle, subs, add = boss_pics.act_idle(files.text(act))
        except KeyError:
            continue
        if idle:
            return {'idle': idle, 'subs': sorted(subs.items()), 'append': add}
    return None


def variety_look(game, vid):
    """Вид разновидности — то, из чего рисуется её модель (как у картинок боссов): модель (с бронёй и частями, которые
    сценарий показывает), материалы, оружие и навешенные части, масштаб и стойка в бою — у болотных ведьм «битвы
    карг» (Эльвара, Игнация) она phase2_idle_01, а не idle_01: модель та же, вид другой. -> словарь (для вида связки)."""
    v = game.mv[vid]
    reader = boss_model.Reader(game.files)
    ao = (v.get('AOFiles') or [None])[0]
    reader.shows = reader.script_shows([x for x in [v.get('BaseMonsterTypeIndex') or v.get('Id')]
                                        + list(v.get('InheritsFrom') or []) if x])
    return {'model': model_tree(reader, ao, skin_sm=armour_of(game, v)) if ao else None, 'skeleton': skeleton_of(reader, ao),
            'weapons': [[bone, model_tree(reader, obj, depth=1) if obj.lower().endswith('.ao') else obj]
                        for bone, obj in weapons_of(game, v)],
            'scale': v.get('ModelSizeMultiplier'), 'stance': combat_stance(game.files, v)}


def skeleton_of(reader, ao):
    return (reader.ao_info(ao).get('skeleton') or '').lower() if ao else ''


def motions(files, aos, clips):
    """Отпечаток того, что у моделей aos показывают анимации clips: события (без их номеров и без звука), окна урона,
    отрезки и кости следов."""
    out = []
    for ao in aos:
        body = Body(files, ao)
        for clip in sorted(clips):
            events = [{k: v for k, v in e.items() if k != 'id'} for e in body.events(clip) if e.get('type') not in SKIP_EVENT_TYPES]
            out.append([clip, list(body.span(clip)), sorted(canon(e) for e in events), body.melee.get(body.span(clip)[0]) or [],
                        {g: body.groups.get(g) for g in sorted({e.get('bone_group') or '' for e in events})}])
    return sha(canon(out))


def hit_clips(game, slug):
    """Анимации петель страницы (стойка одна, без правила связки)."""
    attacks, out = [a for a in game.calc[slug]['attacks'] if not a.get('scene')], set()      # удары помощников — у другого тела
    for vid in dict.fromkeys(a['monster'] for a in attacks):
        if (game.mv.get(vid) or {}).get('AOFiles'):
            loops = plan_variety(game, vid, [a for a in attacks if a['monster'] == vid], stances_of({}), {})[0]
            out |= {c for lp in loops.values() for c, _r in lp['seq'] if c != UNDER}
    return out


def same_model(game, group):
    """Страницы одного вида {слаг: модели} -> [такие же группы]: файлов .ao у вида несколько — вместе остаются те, у кого
    анимации ударов показывают одно и то же (у Аурелиана нет красной метки, которая есть у Бенедикта: петли разные)."""
    if len(set(group.values())) < 2:
        return [group]
    clips, own, out = set(), [], {}
    for slug in group:
        try:
            clips |= hit_clips(game, slug)
        except (Refused, KeyError):
            own.append(slug)                      # ударов не разобрать — и сравнивать нечего
    prints = {aos: motions(game.files, aos, clips) for aos in set(group.values())}
    for slug, aos in group.items():
        out.setdefault((prints[aos], aos if slug in own else ''), {})[slug] = aos
    return list(out.values())


def bundles(game, log=None, before=None):
    """Связки всех страниц боссов сайта (формат договора): {"game", "models": {связка: {ao, look, pages[, kin]}},
    "pages": {слаг: связка}} и страницы без модели. Связка — страницы с одним видом (variety_look: модель, материалы,
    навешенные части, масштаб, стойка в бою) и одними движениями ударов (same_model); удары связку не делят (договор,
    поправка ведущей 2026-12-20: у Графа Жеонора акта и карт ударов 24 и 25 — одна связка). look — первые 12 знаков
    SHA-256 вида. Имя — по файлу модели первой страницы (основа имени, при совпадении — с папкой; вторая связка той же
    модели — «-2»), а у связки из прежнего набора (before — страницы его bundles.json) — прежнее: по имени названы правило,
    папка роликов и адрес на сервере. Порядок страниц — кампания по актам, карты, вершинные; внутри — по слагу. kin — связки с тем же
    скелетом и ровно теми же ударами, но другим видом (Гориан — Пожиратель и Анундр): снимают и выпускают их вместе,
    на сайте они — версии друг друга. Удары статуй и другой обстановки боя (by_scene) не сравниваются: они у арены, не у босса."""
    looks, kinds = {}, {}
    groups, no_model = {}, []
    reader = boss_model.Reader(game.files)
    for slug, b in game.calc.items():
        if not b.get('page'):
            continue
        aos, vids = [], []
        for m in dict.fromkeys(a['monster'] for a in b['attacks']):
            row = game.mv.get(m)
            files = (row or {}).get('AOFiles') or []
            if files:
                vids.append(m)
                if files[0] not in aos:
                    aos.append(files[0])
        if not aos:
            no_model.append(slug)
            continue
        descr = []
        for vid in vids:
            if vid not in looks:
                looks[vid] = canon(variety_look(game, vid))
            if looks[vid] not in descr:
                descr.append(looks[vid])
        look = sha(canon(sorted(descr)))[:12]
        groups.setdefault(look, {})[slug] = tuple(sorted(aos))
        kinds[slug] = canon([sorted({skeleton_of(reader, ao) for ao in aos}), sorted({a['key'] for a in b['attacks'] if not by_scene(a)})])
    found = [(look, g) for look, group in groups.items() for g in same_model(game, group)]
    models, pages = name_groups(found, {s: b.get('section') for s, b in game.calc.items()}, before)
    kin_of(models, pages, kinds)
    return {'game': game.version, 'models': models, 'pages': pages}, no_model


def by_scene(attack):
    """Удар целиком наносит обстановка боя (scene расчёта: статуи зала испытания), а не босс: у него же на другой арене такого удара нет."""
    return bool(attack.get('scene')) and set(attack['scene']) >= set(attack.get('pieces') or ())


def kin_of(models, pages, kinds):
    """Вписать kin — родственные связки: у их страниц одно и то же kinds (скелет и набор ударов). Порядок — как у связок."""
    kin = {}
    for slug, name in pages.items():
        kin.setdefault(kinds[slug], set()).add(name)
    for names in kin.values():
        for name in names if len(names) > 1 else ():
            models[name]['kin'] = [n for n in models if n != name and (n in names or n in models[name].get('kin', ()))]


def pages_before(set_dir):
    """{слаг: связка} прежнего набора: bundles.json папки версии, а в новой версии — самой поздней из прежних; нет — {}."""
    olds = sorted((p for p in set_dir.parent.glob('*/bundles.json') if p.parent != set_dir),
                  key=lambda p: [int(x) for x in re.findall(r'\d+', p.parent.name)], reverse=True)
    path = next((p for p in [set_dir / 'bundles.json'] + olds if p.is_file()), None)
    return json.loads(path.read_text(encoding='utf-8')).get('pages') or {} if path else {}


def name_groups(groups, sections, before=None):
    """[(вид, {слаг: модели} по порядку расчёта)] -> (связки {имя: {ao, look, pages}}, {слаг: имя}). Имя — основа файла
    модели первой страницы строчными (знаки — «-»); основа есть у двух разных моделей — с папкой модели; несколько
    моделей у страницы — через «+»; вторая связка той же модели — «-2» (по первому слагу связки). Связка, страница которой
    есть в прежнем наборе (before — {слаг: связка}), имени не меняет, какая бы страница ни стала первой: новые страницы
    1.0.1 встали раньше прежних и переименовали бы шесть связок; разошлась на две — прежнее у той, где первая из прежних
    страниц. Страницы — по SECTIONS, внутри по слагу; ao — модели страниц в том же порядке."""
    stems = {}
    for key in {aos for _look, group in groups for aos in group.values()}:
        for ao in key:
            s = Path(ao).stem.lower()
            stems[s] = stems.get(s, 0) + 1

    def name(ao):
        p = Path(ao)
        stem = re.sub(r'[^a-z0-9]+', '-', p.stem.lower()).strip('-')
        return stem if stems[p.stem.lower()] == 1 else re.sub(r'[^a-z0-9]+', '-', p.parent.name.lower()) + '-' + stem

    order = {s: i for i, s in enumerate(SECTIONS)}
    models, pages, before = {}, {}, before or {}
    place = lambda s: (order.get(sections.get(s), 99), s)      # noqa: E731
    found = [(look, group, sorted(group, key=place)) for look, group in sorted(groups, key=lambda g: next(iter(g[1])))]
    kept = {}                                                   # прежнее имя -> первая из его страниц
    for s in sorted((s for _look, group, _slugs in found for s in group if s in before), key=place):
        kept.setdefault(before[s], s)
    for look, group, slugs in found:
        model = next((before[s] for s in slugs if s in before and kept[before[s]] == s), None)
        base, n = '+'.join(name(ao) for ao in group[slugs[0]]), 2
        if model is None:
            model = base
            while model in models or model in kept:
                model = '%s-%d' % (base, n)
                n += 1
        models[model] = {'ao': list(dict.fromkeys(ao for s in slugs for ao in group[s])), 'look': look, 'pages': slugs}
        for s in slugs:
            pages[s] = model
    return models, pages


# ---------- выгрузка петли

def reader_for(game, plan, shared, files=None):
    rec = Recorder(files or game.files, shared)
    rd = Reader(rec, cache=shared.setdefault('sk', {}))
    rd.ground = grounds_of(plan.get('act_text') or '')
    if plan.get('sinks'):                         # recipe 5: у принятых раньше держимое стоит в позе стойки
        rd.moves = subs_of(plan.get('act_text') or '')
    v = plan['variety']
    rd.shows = rd.script_shows([x for x in [v.get('BaseMonsterTypeIndex') or v.get('Id')]
                                + list(v.get('InheritsFrom') or []) if x])
    return rec, rd


def extras(plan, loop):
    return [tuple(x) for x in plan['weapons']] + [tuple(x) for x in loop['attach'] if '#' not in x[0]]


def hang(rd, loop):
    """Вещи на вещах петли (held_of) — читателю: он ставит их, когда ставит ту, на которой они висят."""
    rd.more, rd.subs = {}, dict(rd.subs, **{obj.lower(): clip for obj, clip in (loop.get('riders') or {}).items()})
    for bone, obj in loop['attach']:
        if '#' in bone:
            rd.more.setdefault(bone.split('#')[0].lower(), []).append((bone.split('#')[1], obj))


def lengths_of(rd, skeleton, seq, body=None):
    """Длина каждого звена цепочки в кадрах: анимация — её последний ключ, отрезок (body) — его часть, «_under» — SINK и
    HIDE; анимации нет в скелете — Refused."""
    if body is not None:
        full = lengths_of(rd, skeleton, [[body.span(c)[0], r] for c, r in seq if c != UNDER])
        out = {}
        for clip, _r in seq:
            if clip == UNDER:
                out[clip] = int(round((SINK + HIDE) * FPS))
                continue
            base, a, b = body.span(clip)
            out[clip] = int(round(min(full[base] if b is None else b, full[base]) - a))
            if out[clip] < 1:
                raise Refused('отрезок %s пустой: %s с кадра %.1f, а кадров %d' % (clip, base, a, full[base]))
        return out
    sk0 = rd.skeleton(skeleton)
    names = {x['name']: x for x in sk0['anims']}
    out = {}
    for clip, _r in seq:
        if turned(clip)[0] not in names:
            raise Refused('анимации %s нет в скелете %s' % (clip, skeleton))
        sk = rd.skeleton(skeleton, clip)
        keys = [float(k[:, 0].max()) for tr in sk['tracks'].values() for k in tr if k is not None]
        if not keys:
            raise Refused('у анимации %s нет ключей' % clip)
        out[clip] = int(round(max(keys)))
    return out


def body_of(files, plan):
    return Body(files, plan['variety']['AOFiles'][0], plan.get('parts'), plan.get('told'))


def stance_height(game, plan, shared):
    """Рост общей стойки над полом — мера наскока и подкопа."""
    lo, hi = stance_box(game, plan, shared)
    return hi if sunk(lo, hi) else hi - lo


def sunk(lo, hi):
    """Стоит ли босс в земле: общая стойка уходит ниже пола больше чем на долю SUNK её роста."""
    return hi > 0 and lo < -SUNK * (hi - lo)


def stance_box(game, plan, shared):
    """Низ и верх общей стойки (Idle общего блока, без вещей стоек): 0,5-я и 99,5-я доли высот вершин."""
    acts = parse_act(plan['act_text'])
    idle = ((acts.get('Idle') or {}).get('common') or (None, None))[0]
    if not idle:
        return 0.0, 0.0
    _rec, rd = reader_for(game, plan, shared)
    ao = plan['variety']['AOFiles'][0]
    with smooth_keys(shared.setdefault('smd', {})):
        parts = rd.parts_of(ao, idle.split(',')[0].strip(), 0.0, skin_sm=plan['skin'],
                            extra=[tuple(x) for x in plan['weapons']])
    if not parts:
        return 0.0, 0.0
    pos = np.concatenate([p['pos'][np.unique(p['faces'])] for p in parts]) * [1, -1, -1] * plan.get('size', 1.0)
    return float(np.percentile(pos[:, 2], 0.5)), float(np.percentile(pos[:, 2], 99.5))


def loop_plan(plan, loop, height, trail=None, effects=None):
    """Разбор петли для отпечатка: всё, что решает её вид, кроме файлов игры. effects — эффекты удара (boss_fx.facts)."""
    clips = {c for c, _r in loop['seq']}
    acts = parse_act(plan['act_text'])
    run = (acts.get('Charge') or {})
    runs = {r[0].split(',')[0].strip() for r in run.values()}
    out = {'recipe': RECIPE, 'side': SIDE, 'fps': FPS, 'pitch': PITCH, 'yaw': YAW, 'light': LIGHT,
           'options': list(OPTIONS), 'stance': loop['stance'], 'act': loop['act'], 'seq': loop['seq'],
           'attach': loop['attach'], 'skin': plan['skin'], 'weapons': plan['weapons'],
           'charge': round(plan['charge'], 3) if clips & runs else None,
           'height': round(height, 1), 'leap': LEAP_SHARE}
    parts = {c: plan['parts'][c] for c in sorted(clips) if c in (plan.get('parts') or {})}
    if parts:                                     # новые поля — только у петель, где они есть: прежние не переснимать
        out.update(parts=parts, close=CLOSE)
    if loop.get('riders'):
        out['riders'] = loop['riders']
    if clips & walks_of(acts):
        out['walk'] = walk_speed(plan, min(clips & walks_of(acts)))
    if plan.get('size'):
        out['size'] = plan['size']
    if plan.get('stride'):
        out['stride'] = True
    if plan.get('wheel') and clips & walks_of(acts):
        out['wheel'] = plan['wheel']
    if plan.get('lift'):
        out['lift'] = plan['lift']
    if plan.get('cloth'):
        out['cloth'] = plan['cloth']
    if plan.get('springs'):
        out['springs'] = plan['springs']
    if plan.get('coat'):
        out['coat'] = plan['coat']
    if plan.get('yaw'):
        out['yaw'] = plan['yaw']
    if plan.get('lag'):
        out['lag'] = plan['lag']
    over = {layers_of(plan['act_text']).get((plan.get('parts') or {}).get(c, [c])[0]) for c in clips} - {None}
    if over:
        out['layer'] = [sorted(over), LAYER]
    base = {(plan.get('parts') or {}).get(c, [c])[0] for c in clips}
    told = {c: e for c, e in sorted((plan.get('told') or {}).items()) if c in base}
    if told:
        out['told'] = told
    shed = {c: r for c, r in sorted((plan.get('shed') or {}).items()) if c in base}
    if shed:
        out['shed'] = shed
    if plan.get('vanish'):
        out['vanish'] = plan['vanish']
    swing = {c: w for c, w in sorted((plan.get('swing') or {}).items()) if c in base}
    if swing:
        out['swing'] = swing
    if UNDER in clips:
        out['under'] = [SINK, HIDE]
    signs = {c: plan['signs'][c] for c in sorted(clips) if c in (plan.get('signs') or {})}
    if signs:
        out['signs'] = signs
    if trail:
        out['trail'] = trail
    if effects:
        out['effects'] = effects
    return out


def ast_print(rec, path, used):
    """Отпечаток скелета для петли: его кости и данные взятых петлёй анимаций (у вещи без анимаций — их список)."""
    cache = rec.shared.setdefault('ast', {})
    if path not in cache:
        data = rec.shared['raw'].get(path)
        if data is None:
            data = rec.files.get(path)
        r, al, base = boss_model.ast_directory(data)
        parts = {'bones': sha(bytes(data[:r['end']])), 'anims': {}}
        if al:
            u = rec.files.oodle.unbundle(data[base:])
            for a in al:
                parts['anims'][a['name']] = sha(u[a['off']:a['off'] + a['size']])
        cache[path] = parts
    parts = cache[path]
    body = {'bones': parts['bones'], 'anims': {n: parts['anims'].get(n) for n in sorted(used)}}
    if not used:
        body['names'] = sorted(parts['anims'])
    return sha(canon(body))


def ao_print(rec, path, clips):
    """Отпечаток .ao для петли: файл без встроенных списков событий и события её анимаций."""
    cache = rec.shared.setdefault('ao', {})
    if path not in cache:
        data = rec.shared['raw'].get(path)
        if data is None:
            data = rec.files.get(path)
        if data[:2] == b'\xff\xfe':
            text = data[2:].decode('utf-16-le')
        elif len(data) > 1 and data[1] == 0:
            text = data.decode('utf-16-le')
        else:
            text = data.decode('utf-8-sig')
        cache[path] = (sha(re.sub(r"'\[.*?\]'", "''", text, flags=re.S)), ao_events(text))
    model, events = cache[path]
    return sha(canon({'model': model, 'events': {c: events.get(c, []) for c in sorted(clips)}}))


def prints_of(rec, rd, loop, body):
    """{путь: отпечаток} файлов игры, прочитанных петлёй."""
    clips = body.names(loop['seq'])
    out = {}
    for path, digest in sorted(rec.read.items()):
        low = path.lower()
        if low.endswith('.ast'):
            out[path] = ast_print(rec, path, rd.used.get(path, set()))
        elif low.endswith('.ao'):
            out[path] = ao_print(rec, path, clips)
        else:
            out[path] = digest
    return out


def probe(game, plan, loop, shared, files=None):
    """Отпечаток петли без выгрузки кадров: те же файлы, что читает выгрузка (модель в первом кадре каждой анимации
    цепочки, скелет с её анимациями, текстуры частей). -> ({путь: отпечаток}, части первого кадра, заметки разбора,
    моменты попадания — moments_of: в снимок они не входят и считаются заново при каждом запуске)."""
    rec, rd = reader_for(game, plan, shared, files)
    ao = plan['variety']['AOFiles'][0]
    body = body_of(rec, plan)
    hang(rd, loop)
    with smooth_keys(shared.setdefault('smd', {})):
        info = rd.ao_info(ao)
        lengths = lengths_of(rd, info['skeleton'], loop['seq'], body)
        first = None
        for clip, _r in loop['seq']:
            if clip == UNDER:
                continue
            base, a, _b = body.span(clip)
            rd.over(layers_of(plan['act_text']).get(base), 0, 1)
            rd.now = base, a
            parts = rd.parts_of(ao, base, a, skin_sm=plan['skin'], extra=extras(plan, loop))
            first = first or parts
            for tex in dict.fromkeys(p['texture'] for p in parts):
                rec.touch_image(tex)
        if trail_of(plan, body, loop):
            rec.touch_image(plan['trail']['mask'])
        marks = moments_of(rd, info['skeleton'], plan, loop, lengths, body)
    return prints_of(rec, rd, loop, body), first, list(rd.notes), marks


def moments_of(rd, skeleton, plan, loop, lengths, body):
    """Моменты попадания петли: {'hits': [с], 'by_hit': {ключ удара: [с]} — у ударов, которым правило назвало события}."""
    clips = [c for c, _r in loop['seq'] if c != UNDER]
    events = {c: body.events(c) for c in clips}
    full = lengths_of(rd, skeleton, [[body.span(c)[0], 1] for c in clips])
    windows = {c: body.windows(c, full[body.span(c)[0]]) for c in clips} if loop.get('melee') else {}
    out = {'hits': hit_moments(loop['seq'], lengths, events, windows)}
    by_hit = {h: hit_moments(loop['seq'], lengths, events, None, plan['marks'][h]) for h in loop['hits']
              if h in (plan.get('marks') or {})}
    for h, late in (plan.get('late') or {}).items():
        if isinstance(late, dict) and h in by_hit:                 # у каждого события своё ожидание; ближе 0,15 с — одно попадание, как в hit_moments
            got = sorted(round(t + late.get(n, 0.0), 3) for n in plan['marks'][h] for t in hit_moments(loop['seq'], lengths, events, None, [n]))
            by_hit[h] = [t for k, t in enumerate(got) if not k or t - got[k - 1] >= HIT_MERGE - 0.002]
        else:
            by_hit.update({h: [round(t + late, 3) for t in by_hit[h]]} if h in by_hit else {})
        if by_hit.get(h) and by_hit[h][-1] * FPS >= len(frame_list(lengths, loop['seq'])):
            raise Refused('правило: удар %s достаёт на %.2f с, а петля уже кончилась' % (h, by_hit[h][-1]))
    return dict(out, by_hit=by_hit) if by_hit else out


def mask_at(mask, across, age):
    """Непрозрачность следа по его текстуре: across — поперёк ленты, age — возраст куска, оба 0…1 (между точками — по
    прямой)."""
    h, w = mask.shape
    y, x = min(max(across, 0.0), 1.0) * (h - 1), min(max(age, 0.0), 1.0) * (w - 1)
    y0, x0 = min(int(y), h - 2), min(int(x), w - 2)
    fy, fx = y - y0, x - x0
    top = mask[y0, x0] * (1 - fx) + mask[y0, x0 + 1] * fx
    low = mask[y0 + 1, x0] * (1 - fx) + mask[y0 + 1, x0 + 1] * fx
    return float(top * (1 - fy) + low * fy)


def trails_geometry(rd, skeleton, frames, lengths, trails, groups, motion, body, look=None, mask=None, size=1.0):
    """Ленты следов: для каждого кадра петли — куски следа за последние TRAIL_SEG с по точкам костей группы (оси
    Blender), прозрачность по возрасту (кривая color_a дуги игры) и к краям ленты; с look (trail_of) — по текстуре
    следа mask. -> вершины, альфа, четырёхугольники и смещения по кадрам."""
    seg = [(n / FPS, clip) for n, (clip, t) in enumerate(frames) if t == 0.0]
    items = []
    for s0, clip in seg:
        for ts, te, grp in trails.get(clip, []):
            bones = groups.get(grp) or []
            if len(bones) >= 2:
                items.append((s0 + ts, s0 + te, clip, s0, bones))
    samples = []
    for st, en, clip, s0, bones in items:
        base_clip, shift, _end = body.span(clip)
        sk = rd.skeleton(skeleton, base_clip)
        names = [b['name'] for b in sk['bones']]
        idx = [names.index(b) for b in bones if b in names]
        pts = []
        n = int(round((en - st) * FPS * TRAIL_SUB)) + 1
        for k in range(n):
            tt = st + k / (FPS * TRAIL_SUB)
            W = boss_model.world(sk, shift + min((tt - s0) * FPS, lengths[clip]))
            poly = np.array([W[i][3, :3] for i in idx]) * [size, -size, -size] + motion.root_at(seg, tt)
            seglen = np.r_[0, np.cumsum(np.linalg.norm(np.diff(poly, axis=0), axis=1))]
            u = np.linspace(0, seglen[-1], TRAIL_FINE if look else TRAIL_ACROSS)
            pts.append((tt, np.stack([np.interp(u, seglen, poly[:, c]) for c in range(3)], 1)))
        samples.append(pts)
    V, A, Fq, voff, foff = [], [], [], [0], [0]
    nv = 0
    for i in range(len(frames)):
        T = i / FPS
        for pts in samples:
            vis = [(tt, p) for tt, p in pts if T - TRAIL_SEG <= tt <= T]
            if len(vis) < 2:
                continue
            k = len(vis[0][1])
            base = nv
            for tt, p in vis:
                a = float(np.interp((T - tt) / TRAIL_SEG, *TRAIL_ALPHA))
                for j in range(k):
                    V.append(p[j])
                    A.append(look['strength'] * mask_at(mask, j / (k - 1), (T - tt) / TRAIL_SEG) if look else
                             0.75 * a * np.sin(np.pi * j / (k - 1)) ** 1.5)
                    nv += 1
            for r in range(len(vis) - 1):
                for j in range(k - 1):
                    q = base + r * k + j
                    Fq.append((q, q + 1, q + 1 + k, q + k))
        voff.append(nv)
        foff.append(len(Fq))
    return (np.array(V, dtype=np.float32).reshape(-1, 3), np.array(A, dtype=np.float32),
            np.array(Fq, dtype=np.int64).reshape(-1, 4), np.array(voff), np.array(foff))


def under_floor(pos, height, in_ground, most=False):
    """Что петле делать с полом: (cut — то, что ниже пола, не видно; hidden — по кадрам, над полом нет ничего).
    cut — босс стоит в земле (in_ground) или петля уходит под пол глубже DIVE его роста; most — под полом хоть в одном кадре
    больше половины его точек: длинные перья, что волочатся по земле, — ещё не нырок (у роющих под полом весь босс, у птицы — 2 %)."""
    lo, hi = pos[..., 2].min(1), pos[..., 2].max(1)
    deep = float((pos[..., 2] < 0).mean(1).max()) > 0.5 if most else height > 0 and float(lo.min()) < -DIVE * height
    cut = bool(in_ground or deep)
    return cut, (hi <= 0) if cut else np.zeros(len(pos), bool)


def dives_of(hidden):
    """Промежутки [(первый, последний кадр)], когда тела не видно посреди петли: было, пропало и снова вышло."""
    out, start = [], None
    for i, h in enumerate(hidden):
        if h and start is None:
            start = i
        if not h and start is not None:
            if start > 0 and i - start > 1:
                out.append((start, i - 1))
            start = None
    return out


def seen_frames(pos, cut, gone=None):
    """Два кадра для проверки фигуры: первый и средний; у петли, где тело уходит под пол, — первый и ближайший к середине
    из тех, где над полом больше половины того, что бывает видно."""
    mid = len(pos) // 2
    if gone is not None and gone.any():           # тело пропадает посреди петли: ближайшие кадры, где оно есть
        there = np.flatnonzero(~gone)
        return [int(there[0]), int(there[np.argmin(abs(there - mid))])]
    if not cut:
        return [0, mid]
    share = (pos[..., 2] > 0).mean(1)
    good = np.flatnonzero(share >= share.max() / 2)
    return [int(good[0]), int(good[np.argmin(abs(good - mid))])]


def plays_of(files, variety):
    """Объекты, которые монстр ставит по событиям анимаций (его .ot): {(событие, анимация | None): [объект]}."""
    out, seen = {}, set()

    def up(path):
        if path.lower() in seen:
            return
        seen.add(path.lower())
        try:
            text = files.text(path + '.ot')
        except KeyError:
            return
        for base in re.findall(r'^\s*extends\s+"([^"]+)"', text, re.M):
            up(base)
        for name, what in re.findall(r'on_event_(\w+)\s*=\s*\{([^{}]*)\}', text):
            event, _x, clip = name.partition('_for_')
            for obj in re.findall(r"PlayEffect\(\s*'([^']+)'", what):
                out.setdefault((event, clip or None), []).append(obj)
    if variety.get('BaseMonsterTypeIndex'):
        up(variety['BaseMonsterTypeIndex'])
    return out


def arrive(dives, signs):
    """Подкопы, которые кончаются раньше выхода: знак на земле (объект по событию анимации) стоит там, откуда тело выйдет, —
    к нему оно уже доехало. dives — [(с, по)], signs — мгновения знаков."""
    return [(a, min([s for s in signs if a + 0.2 < s < b] or [b])) for a, b in dives]


def signs_of(plan, seg, body):
    """Мгновения петли, когда монстр ставит на землю объект по событию анимации (plan signs)."""
    signs = plan.get('signs') or {}
    return [s0 + float(e.get('time') or 0.0) for s0, clip in seg if clip != UNDER for e in body.events(clip)
            if e.get('name') in signs.get(body.span(clip)[0], ())]


def closed(sk, a, end, n, to=None, start=0.0):
    """Скелет с ещё n ключами в дорожках его анимации, со времени AFTER: последние n кадров отрезка a…end, кость за
    костью переходящие в движение перед его началом, — отрезок становится петлёй без скачка. to, start — скелет с другой
    анимацией и её кадр: петля начинается с них."""
    tracks, to, a = {}, to or sk, a if to is None else start
    for i, tr in sk['tracks'].items():
        new = []
        for keys, goal, size in zip(tr, to['tracks'].get(i) or (None,) * 3, (3, 4, 3)):         # масштаб, поворот, смещение
            if keys is None or goal is None:
                new.append(keys)
                continue
            rows = []
            for j in range(n):
                w = (j + 1) / (n + 1)
                w = w * w * (3 - 2 * w)
                x, y = smooth(keys, end - n + j, size), smooth(goal, max(a - n + j, 0.0), size)
                if size == 4 and float(x @ y) < 0:
                    y = -y
                v = x * (1 - w) + y * w
                rows.append(np.r_[AFTER + j, v / np.linalg.norm(v) if size == 4 else v])
            new.append(np.concatenate([keys[:, :1 + size], np.array(rows, dtype=np.float32)]))
        tracks[i] = tuple(new)
    return dict(sk, tracks=tracks)


def turn_of(rd, skeleton, loop, lengths, body):
    """Петля кончается отрезком правила — его последние кадры переходят в её начало: (скелет с ключами перехода, анимация
    отрезка, сколько кадров) или (None, None, 0). Отрезок сам себе петля — переход короткий, CLOSE; хвост цепочки (босс в покое
    после удара) — две трети хвоста: в игре он успел бы уплыть, а петле надо вернуться."""
    seq = loop['seq']
    if seq[-1][0] not in body.parts:
        return None, None, 0
    name, a, _b = body.span(seq[-1][0])
    if len(seq) == 1 and seq[0][1] == 1:
        n = lengths[seq[0][0]]
        turn = min(CLOSE, n // 3)
        return closed(rd.skeleton(skeleton, name), a, a + n, turn), name, turn
    n = lengths[seq[-1][0]] + 1
    turn = min(CLOSE, n // 3) if turned(name)[1] else n * 2 // 3              # разворот кончается ударом, а не отдыхом
    first, start, _e = body.span(seq[0][0])
    return closed(rd.skeleton(skeleton, name), a, a + n, turn, rd.skeleton(skeleton, first), start), name, turn


def export(game, plan, loop, folder, shared, height, log=print, in_ground=False):
    """Кадры петли -> <folder>/anim.npz и tex<N>.png для boss_clips_blend.py. -> {frames, lengths, notes, parts — части
    первого кадра, prints, travel, trails, pulse, marks, cut}. in_ground — общая стойка босса стоит в земле. Не собрать
    честно — Refused."""
    folder.mkdir(parents=True, exist_ok=True)
    rec, rd = reader_for(game, plan, shared)
    ao = plan['variety']['AOFiles'][0]
    body = body_of(rec, plan)
    hang(rd, loop)
    groups = body.groups
    clips = [c for c, _r in loop['seq'] if c != UNDER]
    events = {c: body.events(c) for c in clips}
    acts = parse_act(plan['act_text'])
    runs = {r[0].split(',')[0].strip() for r in (acts.get('Charge') or {}).values()}
    walks = walks_of(acts)
    ways = glides_of(plan, body, clips)          # путь из правила заменяет скорость бега: у разбега графа Жеонора она вдвое меньше шага
    motion = Motion({c: events.get(c, []) for c in clips},
                    {c: plan['charge'] if c in runs else walk_speed(plan, c) for c in clips if (c in runs or c in walks) and not ways.get(c)}, height,
                    plan.get('size', 1.0) if plan.get('stride') else 1.0)
    for c, way in ways.items():
        motion.moves.setdefault(c, []).extend(way)
        if way:                                  # и условную дальность наскока (полтора роста) тоже
            motion.leaps.pop(c, None)
    trails = {}
    for c in () if plan.get('ribbons') else clips:
        for e in events.get(c, []):
            if e.get('type') == 'TrailsEffectEventType':
                t0 = float(e['time'])
                trails.setdefault(c, []).append((t0, float(e.get('end_time', t0 + 0.2)), e.get('bone_group') or ''))
    with smooth_keys(shared.setdefault('smd', {})):
        info = rd.ao_info(ao)
        swing_on(rd, info['skeleton'], plan, loop, body)
        lengths = lengths_of(rd, info['skeleton'], loop['seq'], body)
        marks = moments_of(rd, info['skeleton'], plan, loop, lengths, body)
        frames = frame_list(lengths, loop['seq'])
        if len(frames) < MIN_LEN * FPS:
            raise Refused('петля короче %.1f с (%d кадров)' % (MIN_LEN, len(frames)))
        base = maps = None
        P, U, F, M, texs, hung = [], [], [], [], [], []
        rd.cloths, rd.law = cloth_law(plan)
        rd.springs = {x['thing'].lower(): {**{SPRINGS[k]: x[k] for k in SPRINGS if k in x}, 'bend_to_animation': True} for x in plan.get('springs') or []}
        layers = layers_of(plan['act_text'])

        def pose(clip, t, n=-1):
            name, a, _b = body.span(clip)
            at = AFTER + n - (len(frames) - turn) if turn and n >= len(frames) - turn else a + t
            rd.over(layers.get(name), n, len(frames))
            rd.now = name, at
            rd.ride(loop.get('riders') or {}, n, len(frames))
            return rd.parts_of(ao, name, at, skin_sm=plan['skin'], extra=extras(plan, loop))

        back, name, turn = turn_of(rd, info['skeleton'], loop, lengths, body)      # отрезок правила: столько последних кадров — переход в начало
        if turn:
            rd.put(info['skeleton'], name, back)  # дорожки с переходом — только этой выгрузке

        def points(parts):
            return np.concatenate([p['pos'][u] for p, u in zip(parts, maps)]) * [1, -1, -1] * plan.get('size', 1.0)
        before = None
        for n, (clip, t) in enumerate(frames):
            if clip == UNDER:                     # уходит вниз с той позы, на которой кончилась прошлая анимация
                if t == 0:
                    held = points(pose(before, float(lengths[before])))
                    depth = float(held[:, 2].max()) * 1.05 + 1.0
                k = min((t + 1) / (SINK * FPS), 1.0)
                P.append(held - [0.0, 0.0, depth * k * k])
                continue
            before = clip
            parts = pose(clip, t, n)
            if rd.cloths is not None:
                hung.append(rd.cloths)
                rd.cloths = []
            if base is None:
                base, maps, off = parts, [], 0
                for p in parts:
                    key = (p['texture'], p.get('cutout', False)) + ((p.get('mat'),) if plan.get('coat') else ())     # один рисунок у двух материалов — разные тела
                    if key not in texs:
                        texs.append(key)
                    used = np.unique(p['faces'])
                    remap = -np.ones(len(p['pos']), dtype=np.int64)
                    remap[used] = np.arange(len(used)) + off
                    maps.append(used)
                    U.append(p['uv'][used])
                    F.append(remap[p['faces']])
                    M.append(np.full(len(p['faces']), texs.index(key)))
                    off += len(used)
                if not parts:
                    raise Refused('у модели нет частей с цветной текстурой')
            elif len(parts) != len(base) or any(len(a['faces']) != len(b['faces']) for a, b in zip(parts, base)):
                raise Refused('части модели меняются по ходу петли (%s, кадр %.0f)' % (clip, t))
            P.append(points(parts))
        seg = [(n / FPS, clip) for n, (clip, t) in enumerate(frames) if t == 0.0]
        cut, hidden = (False, np.zeros(len(P), bool)) if plan.get('lift') else under_floor(np.stack(P), height, in_ground, plan.get('sinks', False))
        motion.dives = arrive([(i / FPS, (j + 1) / FPS) for i, j in dives_of(hidden)], signs_of(plan, seg, body))
        root = np.array([motion.root_at(seg, n / FPS) for n in range(len(frames))])
        if plan.get('lift'):
            root = root + [0.0, 0.0, plan['lift']]
        if len(hung) == len(frames) and boss_sway.same(hung):
            wave(P, hung, base, maps, root, motion.root_at(seg, len(frames) / FPS), plan.get('size', 1.0))
        rd.cloths = None
        if plan.get('wheel'):
            rolls(rd, info['skeleton'], plan['wheel'], plan.get('size', 1.0), frames, seg, events, body, base, maps, P, root)
        soar = soar_in(plan, loop['key'])
        if soar is not None:
            P = [caught_up(p, soar) for p in P]
        spans = [body.span(clip) if clip != UNDER else None for clip, _t in frames]
        gone = body.gone(plan.get('vanish'), spans, [t for _c, t in frames])
        for n in np.flatnonzero(gone):            # все вершины в одной точке у ног: ни тела, ни тени, и кадр оно не раздвигает
            P[n] = np.zeros_like(P[n])
        here = [s and (s[0], (s[1] + t) / FPS) for s, (_c, t) in zip(spans, frames)]
        for when, lost in shed_points(plan.get('shed') or {}, base, maps, body.raw, here):
            rest = np.setdiff1d(np.arange(len(P[0])), lost)
            for n in np.flatnonzero(when):        # спрятанная часть — в одной точке внутри тела: граней у неё нет, и кадр она не раздвигает
                P[n] = P[n].copy()
                P[n][lost] = P[n][rest].mean(axis=0)
        pos = np.stack([p + r for p, r in zip(P, root)]).astype(np.float32)
        names = []
        coats = []
        for i, (tex, _c, *mat) in enumerate(texs):
            try:
                im = rec.image(tex)
            except (KeyError, NotImplementedError, OSError, ValueError):
                raise Refused('текстура не прочиталась: %s' % tex) from None
            im = boss_model.colour_of(im, tex, base)
            if plan.get('coat'):
                im, own = boss_coat.dress(rd, rec, mat[0], im, _c, folder, i, plan['coat'])
                coats.append(own)
            im.save(folder / ('tex%d.png' % i))
            names.append('tex%d.png' % i)
        look = trail_of(plan, body, loop)
        mask = np.asarray(rec.image(look['mask']).convert('L'), dtype=np.float64) / 255.0 if look else None
        tv, ta, tf, tv_off, tf_off = trails_geometry(rd, info['skeleton'], frames, lengths, trails, groups, motion, body,
                                                     look, mask ** look['power'] if look else None, plan.get('size', 1.0))
    # метка «нельзя заблокировать» (unblockable.epk): с какого мгновения петли идёт красная пульсация по краям тела
    pulse = []
    for s0, clip in seg:
        for e in events.get(clip, []):
            if 'unblockable' in (e.get('filename') or '').lower():
                pulse.append(s0 + round(float(e['time']), 3))
    np.savez(folder / 'anim.npz', frames=pos, uv=np.concatenate(U) * [1, -1], faces=np.concatenate(F),
             mats=np.concatenate(M), textures=np.array(names), cutout=np.array([t[1] for t in texs]),
             pulse=np.array(sorted(pulse), dtype=np.float64), fps=np.array(FPS),
             tv=tv, ta=ta, tf=tf, tv_off=tv_off, tf_off=tf_off, root=root.astype(np.float32),
             cut=np.array(cut), look=np.array(seen_frames(np.stack(P), cut, gone)),
             **({'tcol': np.array(look['color'])} if look else {}), **({'coat': np.array(json.dumps(coats))} if coats else {}),
             **({'eye': lagged(root, lag_in(plan, loop)).astype(np.float32)} if plan.get('lag') and np.ptp(root, axis=0).max() > 1 else {}))
    travel = float(np.linalg.norm(root[-1] - [0.0, 0.0, plan.get('lift') or 0.0])) if len(root) else 0.0
    log('  %s: %d frames %s, travel %.0f, trails %d quads, pulse %s%s' % (
        loop['key'], len(frames), loop['seq'], travel, len(tf), ', '.join('%.2f' % x for x in sorted(pulse)) or '-',
        ', cut at the floor, hidden %s' % (['%.2f-%.2f' % x for x in motion.dives] or '-') if cut else ''))
    return {'frames': len(frames), 'lengths': lengths, 'notes': list(rd.notes), 'parts': base,
            'prints': prints_of(rec, rd, loop, body), 'travel': travel, 'trails': int(len(tf)), 'pulse': sorted(pulse),
            'marks': marks, 'events': events, 'cut': cut}


def cloth_law(plan):
    """Поле правила cloth -> (куда складывать вещи с тканью, закон). Нет поля — вещи стоят по костям (None); 1 — ткань принятых
    связок; 2 — ещё и прежний вид физики в .smd, кости полос от корня самой вещи, жёсткость на изгиб и уход под пол вместе с телом
    (boss_model.physics_of и Reader.follow, boss_sway.sway): юбка, плащ и рукава Азинии, пояс и полы Дравена. Новым связкам — 2."""
    return ([] if plan.get('cloth') else None), int(plan.get('cloth') or 1)


SPRINGS = {'force': 'animation_force_factor', 'follow': 'animation_velocity_factor', 'bend': 'bend_stiffness'}


def springs_of(rules):
    """springs правила — [{thing: 'Вещь.ao', force, follow, bend, why}]: навесная вещь, чьё движение сверено с записью боя. Её тянет к своей анимации с
    ускорением force на единицу отхода, follow — доля разницы скоростей в секунду, bend — жёсткость сгиба, и сгиб — к форме анимации. Чисел игры
    хватает не всякой вещи: у щупалец Яманры записано 7, а на записи они возвращаются кольцом за 0,4 секунды, как при 70. -> то же без why."""
    out = []
    for x in rules['springs']:
        if set(x) - {'thing', 'why'} - set(SPRINGS) or not str(x.get('thing', '')).endswith('.ao') or not x.get('why') or not set(x) & set(SPRINGS) or not rules.get('cloth'):
            raise Refused('правило: springs — [{thing: имя.ao, force, follow, bend, why}] при поле cloth')
        out.append({'thing': x['thing'], **{k: float(x[k]) for k in SPRINGS if k in x}})
    return out


def wave(P, hung, base, maps, root, lap, size):
    """Ткань навесных вещей в движении (boss_sway): её вершины в кадрах P — на новых местах. hung — вещи с тканью по кадрам,
    base и maps — части первого кадра и их вершины в общем ряду, root и lap — ход босса по кадрам и за круг в осях Blender."""
    ends = np.cumsum([0] + [len(m) for m in maps])
    axes = np.array([1.0, -1.0, -1.0])
    for i in range(len(hung[0])):
        rows = [row[i] for row in hung]
        slots = [k for k, p in enumerate(base) if any(p is q for q in rows[0]['parts'])]
        for n, pos in enumerate(boss_sway.drape(rows, root * axes / size, lap * axes / size, FPS)):
            for k in slots:
                P[n][ends[k]:ends[k + 1]] = pos[maps[k]] * axes * size


def verdict(notes, parts, loop):
    """Причина не ставить петлю (правила, не имена) или None — заметки разбора первого кадра и части модели."""
    away = boss_pics.stray(parts or [])
    if away:
        return 'часть модели встала в стороне от тела: %s' % away
    mine = {obj.lower() for _b, obj in loop.get('attach') or []}
    for note in notes:
        kind = note[0]
        if kind == 'anim-not-read':
            return 'поза не прочиталась (%s)' % note[2]
        if kind == 'bind-pose' and note[2] == 0:
            return 'у скелета нет анимации — поза сборки, а не из игры'
        if kind in ('fly-off', 'bone-index'):
            return 'поза не легла на сетку (%s) — %s' % ('вершины улетели' if kind == 'fly-off' else 'номер кости вне скелета',
                                                     str(note[1]).rsplit('/', 1)[-1])
        if kind == 'attach-failed':
            return 'часть модели не собралась: %s' % str(note[1]).rsplit('/', 1)[-1]
        if kind == 'attach-bone-unknown' and str(note[1]).lower() in mine:
            return 'вещь стойки не навесилась: нет кости %s' % note[2]
        if kind == 'no-mesh' and note[1] in (loop.get('ao'),):
            return 'у модели нет сетки'
    return None


def away_at(folder, n):
    """Тела на n-м кадре проверки и не должно быть видно: оно за краем камеры (рывок из тумана начинается вне кадра, телепорт уносит тело вверх)
    или растворилось. Пустой снимок тогда — не ошибка."""
    import boss_fx
    camera = Path(folder).parent / 'camera.json'
    if not camera.is_file() or not Path(folder, 'anim.npz').is_file():
        return False
    scene = boss_fx.Scene(folder, json.loads(camera.read_text(encoding='utf-8')), background(), LIGHT)
    with np.load(Path(folder, 'anim.npz')) as d:
        i = int(d['look'][n]) if 'look' in d.files else (0, scene.count // 2)[n]
    pos = scene.frames[i].astype(float)
    at = scene.camera(i).screen(pos * boss_fx.FLIP, SIDE)
    inside = (at[:, :2] >= 0).all(1) & (at[:, :2] < SIDE).all(1)
    return not np.ptp(pos, axis=0).any() or float(inside.mean()) < 0.02


def figure_check(folder):
    """Снимки одной фигуры (check-0.png, check-1.png Blender'а): причина «пустая / тёмная» или None, и яркость. Кадр, на котором тело
    за краем (away_at), в счёт не идёт; за краем оба — смотреть не на что, отказ."""
    from PIL import Image
    lums = []
    for n in (0, 1):
        p = folder / ('check-%d.png' % n)
        if not p.is_file():
            return 'нет снимка фигуры для проверки', 0.0
        px = np.asarray(Image.open(p).convert('RGBA')).astype(np.float64)
        seen = px[:, :, 3] > 128
        if (px[:, :, 3] > 10).sum() < 20 or not seen.any():
            if away_at(folder, n):
                continue
            return 'фигура пустая (кадр %d)' % n, 0.0
        lums.append(float((0.2126 * px[:, :, 0] + 0.7152 * px[:, :, 1] + 0.0722 * px[:, :, 2])[seen].mean() / 255))
    if not lums:
        return 'фигура за краем на обоих кадрах проверки', 0.0
    lum = min(lums)
    if lum < DARK:
        return 'фигура тёмная (яркость %.2f)' % lum, lum
    return None, lum


# ---------- камера связки

def camera_axes(pitch=PITCH, yaw=YAW):
    p, a = math.radians(pitch), math.radians(yaw)
    back = np.array([math.sin(a) * math.cos(p), -math.cos(a) * math.cos(p), math.sin(p)])     # от цели к камере
    fwd = -back
    right = np.cross(fwd, [0.0, 0.0, 1.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    return back, fwd, right, up


def zones_of(plan, body):
    """Места ударов на полу, которые камера связки держит в кадре: вспышка шире оружия, что ударило в землю. Поле zones
    правила: {анимация: {имя события или файл объекта: радиус}}, и места с hold (holds_of) -> [круг на полу, 48×3, в осях кадров от
    места монстра]."""
    out, a, size = [], np.arange(48) * 2 * math.pi / 48, plan.get('size', 1.0)
    for clip, spots in sorted(plan['zones'].items()):
        for name, radius in sorted(spots.items()):
            at = [e.get('position') or e.get('offset') for e in body.raw.get(clip, [])
                  if name in (e.get('name'), str(e.get('ao_type') or '').rsplit('/', 1)[-1])]
            at = [p for p in at if p]
            if not at:
                raise Refused('правило: в кадре держат место «%s» анимации %s, а его в игре нет' % (name, clip))
            out += [np.stack([p[0] * size + radius * np.cos(a), -(p[1] * size + radius * np.sin(a)), np.zeros(48)], 1) for p in at]
    return out + [np.stack([x + r * np.cos(a), -(y + r * np.sin(a)), np.zeros(48)], 1) for x, y, r in plan.get('holds') or []]


def soars(pose, soar):
    """Тело улетело за кадр: большая его часть выше soar. Отдельные точки и у улетевшего лежат на полу — по ним не судят."""
    return soar is not None and float(np.median(pose[:, 2])) > soar


def caught_up(pose, soar):
    """Улетевшее тело — вместе с навесными вещами: такую далёкую позу разбор модели принимает за сбой и оставляет вещь в позе сборки,
    у самой земли (boss_model, «posed vertices fly off»)."""
    if not soars(pose, soar):
        return pose
    far, out = float(np.median(pose[:, 2])), pose.copy()
    out[pose[:, 2] < far / 3, 2] += far
    return out


def soar_in(plan, key, kind='soar'):
    """Выше какой высоты тело петли key считается улетевшим (поле soar правила; kind chase — взлетевшим, но камера идёт за ним); None —
    петля обычная."""
    own = plan.get(kind) or {}
    return min((own[x[0]] for lp in plan['loops'] if own and lp['key'] == key for x in lp['seq'] if x[0] in own), default=None)


def ref_poses(anim_paths, soar=(), step=REF_STEP):
    """Образец камеры: каждый REF_STEP-й кадр каждой петли без перемещения тела, каждая REF_VERTS-я вершина; у петель,
    где то, что под полом, не видно, — только вершины над полом (их меньше REF_SEEN — кадр не в счёт). soar — {файл петли: высота, выше
    которой тело улетело за кадр}: такие кадры тоже не в счёт."""
    poses = []
    for path in anim_paths:
        d = np.load(path)
        f, root = d['frames'], d['eye'] if 'eye' in d.files else d['root']
        cut = 'cut' in d.files and bool(d['cut'])
        for n in range(0, len(f), step):
            p = (f[n] - root[n])[::REF_VERTS]
            if soar and soars(p, soar.get(str(path))):
                continue
            if cut:
                p = p[p[:, 2] > 0]
                if len(p) < REF_SEEN:
                    continue
            poses.append(p)
    return poses


def fit_camera(poses, pitch=PITCH, yaw=YAW, share=SHARE, top=Y_TOP, near=0.0):
    """Камера связки по образцу (позы — кадры всех ударов): перспектива на самом снимке; по сторонам — 3-я и 97-я доля
    рамок поз, сверху — 97-я, снизу — целиком (ноги на полу); поля X_IN / Y_TOP / Y_BOT. Камера сдвигается и отходит,
    пока рамка не встанет в поля. share — другая доля вместо 97 (поле share правила: 100 — в поля встаёт каждый кадр
    целиком, с кончиками лап); top — верх поз в полукадре вместо Y_TOP (поле top правила: дуги взмахов поднимаются
    выше тела, а камера считает по телу); near — ближе этого камера не подходит (у помощника масштаб тот же, что у босса).
    -> {look, dist, size}."""
    back, fwd, right, up = camera_axes(pitch, yaw)
    pts = [p[::2].astype(np.float64) for p in poses]
    lo = np.min([np.percentile(f, 0.5, axis=0) for f in pts], axis=0)
    hi = np.max([np.percentile(f, 99.5, axis=0) for f in pts], axis=0)
    look = (lo + hi) / 2
    size = float(np.max(hi - lo))
    dist = size * 2.0
    tip_x, tip_y = (0.5, 0.1) if share < 100 else (0.0, 0.0)      # сколько процентов точек позы не в счёт: кончики
    edge = 100 - share

    def extents(look, dist):
        cam = look + back * dist
        xs, ys = [], []
        for f in pts:
            d = f - cam
            z = d @ fwd
            x, y = (d @ right) / z / HALF, (d @ up) / z / HALF
            xs.append((np.percentile(x, tip_x), np.percentile(x, 100 - tip_x)))
            ys.append((np.percentile(y, tip_y), np.percentile(y, 100 - tip_y)))
        xs, ys = np.array(xs), np.array(ys)
        return np.percentile(xs[:, 0], edge), np.percentile(xs[:, 1], share), ys[:, 0].min(), np.percentile(ys[:, 1], share)

    for _ in range(8):
        x0, x1, y0, y1 = extents(look, dist)
        look = look + right * ((x0 + x1) / 2) * HALF * dist + up * ((y0 + y1) / 2 - (top - Y_BOT) / 2) * HALF * dist
        k = max((x1 - x0) / (2 * X_IN), (y1 - y0) / (top + Y_BOT))
        dist = max(dist * k, near)
    return {'look': [float(x) for x in look], 'dist': float(dist), 'size': size}


def climb_of(frames, root, cut, camera, soar=None):
    """Подъём камеры за телом по кадрам, в осях Blender. Босс, который взлетает выше кадра, терял бы голову за верхним краем, а отодвинуть
    камеру — значит уменьшить его во всех петлях связки. Верх тела остаётся на CLIMB_TOP; камера поднимается и возвращается плавно, за
    CLIMB_SECONDS до и после, по кругу петли. None — тело за верхний край не выходит или улетает за него совсем (soars): за таким
    камера не гонится, иначе из кадра ушла бы земля."""
    if any(soars(p - root[n], soar) for n, p in enumerate(frames)):
        return None
    back, fwd, _right, up = camera_axes(PITCH, camera.get('yaw', YAW))
    eye, need, over = np.asarray(camera['look'], float) + back * camera['dist'], np.zeros(len(frames)), False
    for n, p in enumerate(frames):
        q = (p - root[n]).astype(float)
        q = (q[q[:, 2] > 0] if cut else q) - eye
        if len(q):
            z, y = q @ fwd, q @ up
            over = over or bool((y > HALF * z).any())          # и то, что взлетело выше самой камеры
            need[n] = max(0.0, ((y - CLIMB_TOP * HALF * z) / (up[2] - CLIMB_TOP * HALF * fwd[2])).max())
    if not over:
        return None
    w = round(CLIMB_SECONDS * FPS)
    held = np.max([np.roll(need, k) for k in range(-w, w + 1)], 0)
    bell = np.hanning(2 * w + 3)[1:-1]
    return sum(b * np.roll(held, k) for k, b in zip(range(-w, w + 1), bell / bell.sum()))


def follow_up(folder, camera, soar=None):
    """Дописать петле подъём камеры (climb_of) в anim.npz -> на сколько самое большее; 0 — камера стоит на обычной высоте."""
    path = Path(folder, 'anim.npz')
    with np.load(path) as d:
        kept = {k: d[k] for k in d.files}
    was = kept.pop('climb', None)
    now = climb_of(kept['frames'], kept.get('eye', kept['root']), 'cut' in kept and bool(kept['cut']), camera, soar)
    if now is None and was is None:
        return 0.0
    np.savez(path, **kept, **({} if now is None else {'climb': now.astype(np.float32)}))
    return 0.0 if now is None else float(now.max())


def camera_moved(old, new, tol=CAMERA_TOL):
    """Камера сдвинулась заметно: цель или отстояние — больше чем на tol от размера кадра."""
    if not old:
        return True
    size = max(float(old['size']), 1e-6)
    shift = float(np.linalg.norm(np.array(old['look']) - np.array(new['look'])))
    return shift > tol * size or abs(float(old['dist']) - float(new['dist'])) > tol * size \
        or abs(float(old['size']) - float(new['size'])) > tol * size or bool(old.get('spot')) != bool(new.get('spot'))


# ---------- снимок и ролик

def anim_stamp(path):
    """Отпечаток содержимого anim.npz (массивы по именам): сам файл — zip со временем записи, его байты каждый раз другие."""
    h = hashlib.sha256()
    with np.load(path) as d:
        for k in sorted(d.files):
            a = d[k]
            h.update(('%s %s %s|' % (k, a.dtype.str, a.shape)).encode())
            h.update(np.ascontiguousarray(a).tobytes())
    return h.hexdigest()


def frames_stamp(folder, camera_path):
    """Отпечаток снимка: сценарий съёмки, камера, поза каждого кадра и картинки тела. Другой — кадры в папке не от него."""
    with np.load(Path(folder, 'anim.npz')) as d:
        skins = [Path(folder, str(n)) for n in d['textures']] if 'textures' in d.files else []
        skins += [Path(folder, n) for own in json.loads(str(d['coat'])) for _k, n in sorted(own.items()) if str(n).endswith('.png')] if 'coat' in d.files else []
    return sha((HERE / 'boss_clips_blend.py').read_bytes() + Path(camera_path).read_bytes()
               + anim_stamp(Path(folder, 'anim.npz')).encode() + b''.join(p.read_bytes() for p in skins))


def render(folder, frames_dir, total, camera_path, blender=boss_pics.BLENDER, log=print, check=True, stop=None):
    """Кадры петли Blender'ом по CHUNK за запуск; перед каждым запуском — идёт ли игра (потоки). Продолжение после
    обрыва: отпечаток снимка (сценарий съёмки, камера и anim.npz) тот же, что у кадров в папке, — готовые куски не
    переснимаются."""
    t0 = time.time()
    total = total if stop is None else min(total, stop)
    stamp = frames_stamp(folder, camera_path)
    mark = Path(frames_dir) / 'stamp.txt'
    if not mark.is_file() or mark.read_text(encoding='utf-8') != stamp:
        if Path(frames_dir).is_dir():
            shutil.rmtree(frames_dir)
        Path(frames_dir).mkdir(parents=True)
        for n in (0, 1):
            Path(folder, 'check-%d.png' % n).unlink(missing_ok=True)
        mark.write_text(stamp, encoding='utf-8')
    for start in range(0, total, CHUNK):
        end = min(start + CHUNK, total)
        if all((Path(frames_dir) / ('f%04d.png' % i)).is_file() for i in range(start, end)) and (
                not (check and start == 0) or Path(folder, 'check-1.png').is_file()):
            log('    frames %d-%d: already there' % (start, end - 1))
            continue
        threads = THREADS_GAME if game_running() else THREADS_FREE
        args = [str(blender), '-b', '--factory-startup', '-t', str(threads), '-P', str(HERE / 'boss_clips_blend.py'),
                '--', str(folder), str(frames_dir), repr(LIGHT), str(SIDE), str(start), str(min(start + CHUNK, total)),
                str(threads), repr(PITCH), str(camera_path), ','.join(sorted(OPTIONS))]
        if check and start == 0:
            args.append('check')
        r = subprocess.run(args, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=3600)
        if r.returncode != 0 or 'RENDERED' not in r.stdout:
            raise RuntimeError('blender: ' + (r.stderr or r.stdout)[-800:])
        log('    frames %d-%d: %d threads' % (start, min(start + CHUNK, total) - 1, threads))
    log('    rendered in %.0f s' % (time.time() - t0))


def background(side=SIDE):
    """Фон рамки, как его рисует браузер: основа BG + голубое свечение от центра к прозрачному на 80 % радиуса
    (radial-gradient(closest-side, …)) — numpy float side×side×3."""
    y, x = np.mgrid[0:side, 0:side] + 0.5
    r = np.hypot(x - side / 2, y - side / 2) / (side / 2)
    a = np.clip(1 - r / GLOW[2], 0, 1)[..., None] * GLOW[1]
    return np.array(BG, float) * (1 - a) + np.array(GLOW[0], float) * a


def encode(frames_dir, bg_png, out_base, threads, log=print):
    """Ролики петли: AV1 и H.264 (фон впечатан, yuv420p, без звука, +faststart) -> {кодек: путь}."""
    out = {}
    for codec, args in (('av1', AV1 + ['-svtav1-params', '%s:lp=%d' % (AV1_MORE, threads)]), ('h264', H264 + ['-threads', str(threads)])):
        target = Path('%s.%s.mp4' % (out_base, codec))
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-framerate', str(FPS), '-loop', '1', '-i', str(bg_png),
                        '-framerate', str(FPS), '-i', str(frames_dir / 'f%04d.png'), '-filter_complex',
                        '[0][1]overlay=shortest=1:format=rgb,' + COLOR, '-r', str(FPS)] + args
                       + ['-an', '-movflags', '+faststart', str(target)], check=True)
        out[codec] = target
    return out


def probe_video(path):
    """Ролик глазами ffprobe: {codec, w, h, pix, frames, audio} или None (нет ffprobe)."""
    try:
        r = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-show_entries',
                            'stream=codec_type,codec_name,width,height,pix_fmt,nb_read_frames', '-of', 'json', str(path)],
                           capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode:
        return None
    streams = json.loads(r.stdout).get('streams') or []
    v = next((s for s in streams if s.get('codec_type') == 'video'), {})
    return {'codec': v.get('codec_name'), 'w': v.get('width'), 'h': v.get('height'), 'pix': v.get('pix_fmt'),
            'frames': int(v.get('nb_read_frames') or 0), 'audio': any(s.get('codec_type') == 'audio' for s in streams)}


def still(frame_png, bg, target):
    """Кадр удара без своего движения: кадр петли на фоне рамки, webp q90."""
    from PIL import Image
    fr = np.asarray(Image.open(frame_png).convert('RGBA'), float)
    a = fr[..., 3:4] / 255.0
    img = fr[..., :3] * a + bg * (1 - a)
    Image.fromarray(np.round(img).astype(np.uint8)).transpose(Image.Transpose.FLIP_LEFT_RIGHT).save(target, quality=90)      # как MIRROR


# ---------- удары без своего движения, index.json

def words(piece):
    """Слова Id части строчными (по большим буквам и цифрам), без ничего не называющих."""
    return {x.lower() for x in re.findall(r'[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+', piece)} - GENERIC_WORDS


def silent_links(plan, events, fixes=None):
    """Удар без своего движения -> запись index.json: по названию — часть удара, в имени анимации или в событиях петли
    которого есть слово Id его частей (слова стоек правила не в счёт), если такой удар один; иначе — приём выбирает
    сервер. fixes — ручные поправки правила {ключ: {part_of} | {reason: server}}."""
    fixes = fixes or {}
    skip = {s['word'].lower() for s in plan['stances'] if s.get('word')}
    by_key = {a['key']: a for a in plan['attacks']}
    out = {}
    for key in plan['silent_keys']:
        fix = fixes.get(key)
        if fix:
            out[key] = dict(fix)
            continue
        ws = set()
        for p in by_key[key]['pieces']:
            ws |= words(p)
        ws -= skip
        owners = []
        for lp in plan['loops']:
            for clip, _r in lp['seq']:
                names = set(clip.lower().replace('_', ' ').split())
                names |= {(e.get('name') or e.get('type') or '').lower() for e in events.get(clip, [])
                          if e.get('type') not in SKIP_EVENT_TYPES}
                if ws & names:
                    for h in lp['hits']:
                        if h not in owners:
                            owners.append(h)
        out[key] = {'part_of': owners[0]} if len(owners) == 1 else {'reason': 'server'}
    return out


def index_of(game, plan, loops_done, links, stills, rules):
    """index.json связки (договор, формат 1) или (None, причина): каждый ключ удара — ровно одна запись."""
    acc = rules.get('accepted')
    if not acc:
        return None, 'связку автор ещё не принял (accepted в правиле) — index.json не пишется'
    cast = [plan, *(plan.get('helpers') or {}).values()]
    phase = {s['key']: s['phase'] for part in cast for s in part['stances'] if 'phase' in s}
    one = {k: 'phase-%d' % (n + 1) for k, n in phase.items()}          # крупный и дальний план одной фазы — одна стойка набора
    names = {one.get(s['key'], s['key']): s.get('names') or {} for part in cast for s in part['stances']}
    hits, used = {}, set()
    order = {k: n for n, k in enumerate([k for k in names if k not in one.values()] + sorted(set(one.values())))}
    bare = [s['key'] for s in plan['stances'] if not s.get('names')] if len(plan['stances']) == 1 else []     # стойка одна и без имени —
    for part in cast:                                                                                         # под ней и петли помощников
        for lp in part['loops']:
            rec = loops_done.get(lp['key'])
            if not rec:
                continue
            stance = one.get(lp['stance'], lp['stance'])
            stance = stance if names[stance] else (bare or [stance])[0]
            used.add(stance)
            for h in lp['hits']:
                hits.setdefault(h, {'loops': []})['loops'].append(
                    {'stance': stance, 'file': lp['key'], 'len': rec['len'],
                     'hits': (rec.get('by_hit') or {}).get(h, rec['hits'])})
    for v in hits.values():
        v['loops'].sort(key=lambda x: order[x['stance']])
    for key, link in links.items():
        if key in hits:                           # один удар двух помощников: у второго движение есть
            continue
        if link.get('part_of') and link['part_of'] in hits and stills.get(key):
            hits[key] = {'silent': {'reason': 'name', 'part_of': link['part_of'], 'still': stills[key]}}
        else:
            hits[key] = {'silent': {'reason': 'server'}}
    keys = sorted({a['key'] for part in cast for a in part['attacks']})
    missing = [k for k in keys if k not in hits]
    if missing:
        return None, 'у ударов %s не осталось ни одной петли — index.json не пишется' % ', '.join(missing)
    used = sorted(used, key=lambda k: order[k])
    lacking = [k for k in used if set(LANGS) - set(names[k]) and (names[k] or len(used) > 1)]
    if lacking:
        return None, 'у стоек %s нет имён на всех 10 языках' % ', '.join(lacking)
    return {
        'format': FORMAT, 'game': game.version, 'bundle': plan['name'], 'pages': plan['pages'],
        'accepted': {'date': acc['date'], 'game': acc['game']},
        'frame': {'side': SIDE, 'bg': '#%02x%02x%02x' % BG, 'glow': {'rgb': list(GLOW[0]), 'alpha': GLOW[1], 'to': GLOW[2]}},
        'files': dict(FILES),
        'stances': [{'key': k, 'names': {lang: names[k].get(lang, '') for lang in LANGS}, **({'phase': int(k[6:]) - 1} if k in one.values() else {})} for k in used],
        'hits': {k: hits[k] for k in keys},
    }, None


# ---------- пересборка: прежний набор

def base_manifest(set_root, version, name):
    """Набор, с которым сверяться: manifest.json этой версии игры, иначе — самой поздней прежней. -> (манифест, папка
    связки) или ({}, None)."""
    here = Path(set_root) / version / name / 'manifest.json'
    if here.is_file():
        return json.loads(here.read_text(encoding='utf-8')), here.parent
    older = []
    for p in Path(set_root).glob('*/%s/manifest.json' % name):
        v = p.parent.parent.name
        if version_key(v) < version_key(version):
            older.append((version_key(v), p))
    if older:
        p = max(older)[1]
        return json.loads(p.read_text(encoding='utf-8')), p.parent
    return {}, None


def shelf(base, was, done, stills):
    """Версия, в папке которой ролики и кадры связки уже лежат на сервере, или None. base и was — manifest.json и index.json прежнего
    набора (нет index.json — его не выкладывали), done и stills — нынешние. После патча у нетронутой связки меняется только номер
    версии: те же файлы остаются на прежнем месте, выкладывать надо одни переснятые. Другой хоть один файл — вся связка в своей папке."""
    if not was:
        return None
    loops, frames = base.get('loops') or {}, base.get('stills') or {}
    same = all((loops.get(k) or {}).get(c) == rec[c] for k, rec in done.items() for c in FILES) and all(
        (frames.get(n) or {}).get('sha') == rec['sha'] for n, rec in stills.items())
    return was.get('folder') or was['game'] if same else None


def fresh_folder(rules, version):
    """Папка на сервере, которую называет правило (folder), или None. Нужна, когда ролики сняли заново, а версия игры та же: прежние
    остаются на месте — их просят страницы, выложенные раньше, и сутки помнят браузеры, — а новые ложатся в папку
    <версия игры>.<день замены ГГГГММДД>. Названная для прежней версии не в счёт: снятое после патча и так в новой папке."""
    named = rules.get('folder')
    if named is None:
        return None
    if not re.fullmatch(r'\d+(?:\.\d+)+\.20\d{6}', str(named)):
        raise Refused('правило: folder — <версия игры>.<день замены ГГГГММДД>, а не %s' % named)
    return named if named.rsplit('.', 1)[0] == version else None


def same_loop(base, key, entry, folder):
    """Петля в прежнем наборе та же: разбор и отпечатки файлов игры совпали, оба ролика на месте и те же байты."""
    old = (base.get('loops') or {}).get(key)
    if not old or folder is None or old.get('plan') != entry['plan'] or old.get('inputs') != entry['inputs']:
        return False
    if old.get('ground', GROUND) != GROUND or old.get('fx') != entry.get('fx'):
        return False
    for codec, pat in FILES.items():
        p = folder / pat.format(file=key)
        if not p.is_file() or sha(p.read_bytes()) != old.get(codec):
            return False
    return True


def changed_inputs(base, key, entry):
    """Чем петля разошлась с прежним набором: 'разбор', пути файлов игры (новые, другие, пропавшие)."""
    old = (base.get('loops') or {}).get(key) or {}
    if not old:
        return ['нет в наборе']
    out = []
    if old.get('plan') != entry['plan'] or old.get('ground', GROUND) != GROUND:
        out.append('разбор')
    for name in ('inputs', 'fx'):
        a, b = old.get(name) or {}, entry.get(name) or {}
        out += sorted(p for p in set(a) | set(b) if a.get(p) != b.get(p))
    return out


def prints_now(files, old):
    """Отпечатки тех же файлов игры сейчас: {путь: sha256 или None — файла больше нет}. Эффекты петли читают файлы один
    из другого, поэтому новый файл появляется в списке только вместе с переменой прежнего — хватает прежнего списка."""
    rec, out = Recorder(files), {}
    for path in old:
        try:
            if path.lower().endswith('.dds'):
                rec.dds(path)
            else:
                rec.get(path)
        except KeyError:
            pass
        out[path] = rec.read.get(path)
    return out


# ---------- связка целиком

def light_spot(camera, pool=None):
    """Световое пятно пола, когда босс стоит далеко от цели камеры (бьёт далеко вперёд): обычное пятно — круг полушириной FADE_IN кадра под
    целью, и босс оказался бы за его краем, в темноте. Такому — овал от места за спиной босса до той же дальней границы: at — середина,
    long — полуось вдоль, turn — куда вытянут. Босс у круга — None. pool — концы овала по правилу (pool_of): за спиной и впереди; кончается он в кадре, иначе край кадра
    срезал бы его."""
    x, y = camera['look'][:2]
    ahead, wide = math.hypot(x, y), FADE_IN * HALF * camera['dist']
    if pool:
        line = (x / ahead, y / ahead) if ahead > 1 else (0.0, 1.0)
        back, fwd, right, up = camera_axes(PITCH, camera.get('yaw', YAW))
        for end in (-pool[0], pool[1]):
            d = np.array([line[0] * end, line[1] * end, 0.0]) - np.asarray(camera['look'], float) - back * camera['dist']
            if max(abs(d @ right), abs(d @ up)) > HALF * (d @ fwd):
                raise Refused('правило: pool — пятно света кончается за краем кадра (%s)' % ('впереди' if end > 0 else 'за спиной'))
        half = (pool[1] - pool[0]) / 2
        return {'at': [line[0] * half, line[1] * half], 'long': (pool[0] + pool[1]) / 2, 'turn': math.atan2(line[1], line[0])}
    if ahead <= IN_LIGHT * wide:
        return None
    k = (ahead + 0.4 * wide) / 2 / ahead
    return {'at': [x * k, y * k], 'long': (ahead + 1.6 * wide) / 2, 'turn': math.atan2(y, x)}


def camera_for(plan, body, anims, boss=None):
    """Камера одного тела: по его позам из файлов anims и по местам ударов. Помощника снимают в масштабе босса — не ближе его камеры boss и с
    его клеткой пола: вещи на карточках одной страницы одного роста. Вещи больше кадра цель называет правило (look), отстояние — как у босса."""
    if plan.get('look'):
        if not boss:
            raise Refused('правило: look — цель камеры помощника, а камеры самого босса ещё нет')
        got = dict(boss, look=list(plan['look']), dist=plan.get('away', boss['dist']))
        got.pop('yaw', None)
    else:
        gone = {str(p): min((h for h in (soar_in(plan, Path(p).parent.name, x) for x in ('soar', 'chase')) if h is not None), default=None)
                for p in anims} if plan.get('soar') or plan.get('chase') else {}
        every = {'step': 1} if plan.get('lag') else {}      # короткий взмах меча на два кадра образец через кадр не видел, и клинок резало краем
        got = fit_camera(ref_poses(anims, **every, **({'soar': gone} if gone else {})) + zones_of(plan, body), share=plan['share'], top=plan.get('top', Y_TOP), **({'yaw': plan['yaw']} if plan.get('yaw') else {}), **({'near': boss['dist']} if boss else {}))
        got = dict(got, size=boss['size']) if boss else got
    got.pop('spot', None)
    if plan.get('cell'):                          # пол расчерчен клеткой этого тела: у порочного волка она крупнее, чем у графа
        got = dict(got, size=plan['cell'])
    if plan.get('yaw'):
        got['yaw'] = plan['yaw']
    spot = light_spot(got, plan.get('pool')) if plan.get('oval') else None
    return dict(got, spot=spot) if spot else got


class Actor:
    """Кого снимают: сам босс связки (who — None) или помощник из её правила (helpers). Тело, действия, эффекты, рост, камера и папка
    кадров у каждого свои, а ролики, index.json и manifest.json у связки общие: у петли помощника в manifest.json есть of — его имя."""

    def __init__(self, who, plan, rules, work, base):
        self.who, self.plan, self.rules, self.work = who, plan, rules, work
        was = base if who is None else dict((base.get('helpers') or {}).get(who) or {}, coding=base.get('coding'))
        self.base = dict(was, loops={k: v for k, v in (base.get('loops') or {}).items() if v.get('of') == who})
        self.camera, self.fx = self.base.get('camera'), rules.get('effects')
        self.entries, self.exported, self.keys, self.stale = {}, {}, [], []


def framing(plan):
    """Что из правила решает кадр тела, кроме его поз, — для manifest.json; обычное не пишется."""
    return {**({'share': plan['share']} if plan['share'] != SHARE else {}), **({'zones': plan['zones']} if plan['zones'] else {}),
            **({'holds': plan['holds']} if plan.get('holds') else {}), **({'top': plan['top']} if plan.get('top') else {}), **{k: plan[k] for k in ('soar', 'chase', 'pool') if plan.get(k)}}


def build(game, name, models, set_root, work, args, rules_dir=RULES, log=print, files=None):
    """Связка: разбор, отпечатки, выгрузка, камера, снимок, ролики, index.json, manifest.json. -> отчёт. files — другие
    файлы игры (проверка пересборки: один файл подменён) — через них идёт всё чтение связки, иначе общий кэш отпечатков
    запомнил бы часть файлов прежними."""
    if files is not None:
        game = copy.copy(game)
        game.files = files
    rules = load_rules(name, rules_dir)
    report = {'bundle': name, 'rendered': [], 'kept': [], 'carried': [], 'refused': {}, 'stale': {}, 'index': None}
    pages = (models.get(name) or {}).get('pages') or []
    report['pages'] = pages
    base, base_dir = base_manifest(set_root, game.version, name)
    lead = base.get('lead') or (base.get('pages') or [None])[0]     # снято с босса этой страницы: новая страница связки (Иктаб
    order = sorted(pages, key=lambda s: s != lead)                  # у Повелителя Ямы) его не сменяет — принятое не переснимать
    try:
        fresh = fresh_folder(rules, game.version)
        plan = plan_bundle(game, name, order, rules)
    except (Refused, KeyError) as e:
        report['why'] = str(e)
        log('%s: no bundle — %s' % (name, e))
        return report
    out_dir, wdir, shared = Path(set_root) / game.version / name, Path(work) / name, {}
    cast = [Actor(None, plan, rules, wdir, base)] + [
        Actor(who, part, helper_rules(rules, who), wdir / who, base) for who, part in (plan.get('helpers') or {}).items()]
    if any(one.fx for one in cast):
        import boss_fx
    for one in cast:
        part, t0 = one.plan, time.time()
        for hit, piece, why in part['refused']:
            report['refused']['%s/%s' % (hit, piece)] = why
        box = stance_box(game, part, shared) if part['loops'] else (0.0, 0.0)
        one.in_ground = sunk(*box)
        one.height = box[1] if one.in_ground else box[1] - box[0]
        one.body = body_of(game.files, part)
        for lp in list(part['loops']):
            try:
                prints, _parts, _notes, marks = probe(game, part, lp, shared)
            except (Refused, KeyError, ValueError) as e:
                report['refused'][lp['key']] = str(e)
                log('  %s: refused — %s' % (lp['key'], e))
                part['loops'].remove(lp)
                continue
            look = trail_of(part, one.body, lp)
            try:
                fx = boss_fx.facts(game, part, lp, one.body, one.rules) if one.fx else None
            except KeyError as e:
                report['refused'][lp['key']] = 'правило эффектов называет то, чего нет в игре: %s' % e
                log('  %s: refused — effects: no %s in the game' % (lp['key'], e))
                part['loops'].remove(lp)
                continue
            one.entries[lp['key']] = {'plan': sha(canon(loop_plan(part, lp, one.height, look, fx))), 'inputs': prints, 'marks': marks}
            if one.fx:
                one.entries[lp['key']]['fx'] = prints_now(game.files, (one.base['loops'].get(lp['key']) or {}).get('fx') or {})
        log('%s: %d loops, %d silent; prints in %.0f s; base %s' % (
            '/'.join([name] + [one.who] * bool(one.who)), len(part['loops']), len(part['silent_keys']), time.time() - t0, base_dir or '-'))
        one.keys = [lp['key'] for lp in part['loops']]
        one.stale = [k for k in one.keys if args.force or not same_loop(one.base, k, one.entries[k], base_dir)]
        for k in one.stale:
            report['stale'][k] = changed_inputs(one.base, k, one.entries[k]) or ['нет роликов']
        for what, now, then in (('доля кадров камеры', part['share'], one.base.get('share', SHARE)),
                                ('верх поз в кадре', part.get('top', Y_TOP), one.base.get('top', Y_TOP)),
                                ('взлёт за кадр', [part.get('soar'), part.get('chase')], [one.base.get('soar'), one.base.get('chase')]),
                                ('пятно света', part.get('pool'), one.base.get('pool')),
                                ('места ударов в кадре', [part['zones'], part.get('holds') or []], [one.base.get('zones') or {}, one.base.get('holds') or []]),
                                ('сжатие', CODING, one.base.get('coding'))):
            if one.base['loops'] and now != then:     # другой кадр или другое сжатие — все петли (готовые кадры в папке работы годятся)
                for k in one.keys:
                    report['stale'].setdefault(k, []).append(what)
                one.stale = list(one.keys)
    keys, stale = [k for one in cast for k in one.keys], [k for one in cast for k in one.stale]
    report['plan'] = {'loops': keys, 'silent': [k for one in cast for k in one.plan['silent_keys']]}
    if args.dry:
        log('%s: would re-shoot %d of %d: %s' % (name, len(stale), len(keys), ', '.join(stale) or '-'))
        return report
    out_dir.mkdir(parents=True, exist_ok=True)
    wdir.mkdir(parents=True, exist_ok=True)
    from PIL import Image
    bg, bg_png, was, done = background(), wdir / '_bg.png', Path(work) / 'was' / name, {}
    Image.fromarray(np.round(bg).astype(np.uint8)).save(bg_png)
    for one in cast:
        part = one.plan
        one.work.mkdir(parents=True, exist_ok=True)
        boss = cast[0].camera if one.who else None
        if one.who and one.camera and camera_moved(base.get('camera'), boss):
            one.stale = list(one.keys)
        if one.stale:
            for lp in part['loops']:
                try:
                    one.exported[lp['key']] = export(game, part, lp, one.work / lp['key'], shared, one.height, log, one.in_ground)
                except Refused as e:
                    report['refused'][lp['key']] = str(e)
                    log('  %s: refused — %s' % (lp['key'], e))
            for k, ex in one.exported.items():
                if ex['prints'] != one.entries[k]['inputs']:
                    log('  %s: WARNING files read by the export differ from the probe: %s' % (
                        k, sorted(set(ex['prints']) ^ set(one.entries[k]['inputs']))[:6]))
            new = camera_for(part, one.body, [one.work / k / 'anim.npz' for k in one.keys if k in one.exported], boss)
            if camera_moved(one.camera, new):
                if one.camera and set(one.stale) != set(one.keys):
                    log('  camera moved — every loop of the bundle is re-shot')
                one.stale = list(one.keys)
                one.camera = new
            log('  camera look %s dist %.1f size %.1f' % ([round(x, 1) for x in one.camera['look']], one.camera['dist'], one.camera['size']))
            for k in one.exported if part.get('climb') else ():
                high = follow_up(one.work / k, one.camera, soar_in(part, k))
                if high:
                    log('  %s: the camera climbs after the body by %.0f' % (k, high))
        cam_path = one.work / 'camera.json'
        cam_path.write_text(json.dumps(one.camera or {}), encoding='utf-8')
        shot = {}                                     # снятые кадры тела: {петля: яркость фигуры}
        for k in one.keys:
            lp = next(x for x in part['loops'] if x['key'] == k)
            old = one.base['loops'].get(k) or {}
            if k not in one.stale:
                if base_dir is not None and base_dir.resolve() != out_dir.resolve():
                    for pat in FILES.values():
                        shutil.copyfile(base_dir / pat.format(file=k), out_dir / pat.format(file=k))
                    report['carried'].append(k)
                else:
                    report['kept'].append(k)
                done[k] = dict({x: v for x, v in old.items() if x != 'by_hit'}, plan=one.entries[k]['plan'],
                               inputs=one.entries[k]['inputs'], **one.entries[k]['marks'])
                continue
            ex = one.exported.get(k)
            if ex is None:
                continue
            why = verdict(ex['notes'], ex['parts'], dict(lp, ao=part['variety']['AOFiles'][0]))
            if why:
                report['refused'][k] = why
                log('  %s: refused — %s' % (k, why))
                continue
            frames_dir = one.work / k / 'frames'
            log('  %s: rendering %d frames' % (k, ex['frames']))
            try:
                render(one.work / k, frames_dir, ex['frames'], cam_path, args.blender, log)
            except (RuntimeError, subprocess.TimeoutExpired, OSError) as e:
                report['refused'][k] = 'снимок не удался: %s' % str(e)[-300:]
                log('  %s: refused — %s' % (k, report['refused'][k]))
                continue
            why, lum = figure_check(one.work / k)
            if why:
                report['refused'][k] = why
                log('  %s: refused — %s' % (k, why))
                continue
            shot[k] = lum
        painted = {}
        if one.fx and shot:                              # снаряды, пыль, камни, слизь — поверх готовых кадров тела
            job = boss_fx.Job(name, order, rules, one.work, game.dat, game.calc_file, getattr(args, 'game', None), getattr(args, 'oodle', None), files, one.who)
            for k in shot:                            # петле — свои процессы: разобранные картинки прежних петель не копятся
                painted.update(boss_fx.paint(job, [k], workers=fx_workers(), log=log, plans={k: one.entries[k]['plan']}))
            report.setdefault('effects', {}).update({k: {'said': v['said'], 'skipped': v['skipped']} for k, v in painted.items()})
        for k, lum in shot.items():
            ex, old = one.exported[k], one.base['loops'].get(k) or {}
            threads = FFMPEG_GAME if game_running() else FFMPEG_FREE
            made = encode(one.work / k / (boss_fx.FRAMES if one.fx else 'frames'), bg_png, one.work / k / k, threads, log)
            bad = []
            for codec, path in made.items():
                got = probe_video(path)
                want = {'codec': {'av1': 'av1', 'h264': 'h264'}[codec], 'w': SIDE, 'h': SIDE, 'pix': 'yuv420p',
                        'frames': ex['frames'], 'audio': False}
                if got is not None and got != want:
                    bad.append('%s %s' % (codec, {x: got[x] for x in got if got[x] != want[x]}))
            if bad:
                report['refused'][k] = 'ролик не по договору: %s' % '; '.join(bad)
                log('  %s: refused — %s' % (k, report['refused'][k]))
                continue
            for codec, path in made.items():
                target = out_dir / FILES[codec].format(file=k)
                if target.is_file() and old:
                    was.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(target, was / target.name)
                shutil.copyfile(path, target)
            done[k] = {'plan': one.entries[k]['plan'], 'inputs': one.entries[k]['inputs'], 'frames': ex['frames'],
                       'len': round(ex['frames'] / FPS, 3), **ex['marks'], 'lum': round(lum, 3),
                       'travel': round(ex['travel'], 1), 'trails': ex['trails'], 'pulse': ex['pulse'],
                       'av1': sha(made['av1'].read_bytes()), 'h264': sha(made['h264'].read_bytes())}
            if ex['cut']:
                done[k]['ground'] = GROUND
            if one.fx:                                # то, что прочитано и телом, уже есть в inputs
                done[k]['fx'] = {p: s for p, s in sorted(painted[k]['files'].items()) if p not in one.entries[k]['inputs']}
            if one.who:
                done[k]['of'] = one.who
            report['rendered'].append(k)
    # удары без своего движения: по названию — кадр still из первого кадра первой петли удара, частью которого он назван
    one = cast[0]
    events = {c: one.body.events(c) for lp in plan['loops'] for c, _r in lp['seq'] if c != UNDER}
    links = silent_links(plan, events, (rules.get('fixes') or {}).get('silent'))
    links.update({k: {'reason': 'server'} for x in cast[1:] for k in x.plan['silent_keys']})
    stills, still_rec = {}, {}
    for key, link in links.items():
        parent = link.get('part_of')
        first = next((lp['key'] for lp in plan['loops'] if parent in lp['hits'] and lp['key'] in done), None)
        if not first:
            continue
        name_still = 'still-%s.webp' % first
        target = out_dir / name_still
        old = (base.get('stills') or {}).get(name_still) or {}
        prev = base_dir / name_still if base_dir is not None else None
        fresh = (first not in report['rendered'] and old.get('from') == done[first].get('h264') and prev is not None
                 and prev.is_file() and sha(prev.read_bytes()) == old.get('sha'))
        if fresh:
            if prev.resolve() != target.resolve():
                shutil.copyfile(prev, target)
        elif name_still not in still_rec:
            src_png = wdir / first / 'frames' / 'f0000.png'
            if not src_png.is_file():
                if first not in one.exported:
                    lp = next(x for x in plan['loops'] if x['key'] == first)
                    one.exported[first] = export(game, plan, lp, wdir / first, shared, one.height, log, one.in_ground)
                render(wdir / first, wdir / first / 'frames', 1, wdir / 'camera.json', args.blender, log, check=False, stop=1)
            if target.is_file():
                was.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(target, was / target.name)
            still(src_png, bg, target)
        stills[key] = name_still
        still_rec[name_still] = {'from': done[first].get('h264'), 'sha': sha(target.read_bytes())}
    report['silent'] = {k: dict(v, still=stills.get(k)) for k, v in links.items()}
    index, why = index_of(game, dict(plan, pages=list(pages)), done, links, stills, rules)
    acc = rules.get('accepted') or {}
    if index and acc.get('game') != game.version and report['rendered']:
        index, why = None, 'петли изменились после принятия на %s — нужен лист и слово автора' % acc.get('game')
    idx = out_dir / 'index.json'
    prev = base_dir / 'index.json' if base_dir is not None else None
    folder = shelf(base, json.loads(prev.read_text(encoding='utf-8')) if prev is not None and prev.is_file() else None, done, still_rec) or fresh
    if index and folder and folder != game.version:
        index['folder'] = folder
    if idx.is_file() and (report['rendered'] or not index):
        was.mkdir(parents=True, exist_ok=True)           # для листа «было / стало»
        shutil.copyfile(idx, was / 'index.json')
    if index:
        write_json(idx, index)
        report['index'] = str(idx)
    else:
        idx.unlink(missing_ok=True)
        report['index_why'] = why
        log('%s: no index.json — %s' % (name, why))
    keep = {FILES[c].format(file=k) for k in done for c in FILES} | set(still_rec) | {'index.json', 'manifest.json'}
    for p in out_dir.iterdir():
        if p.is_file() and p.name not in keep:
            was.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(was / p.name))
            log('  %s: no longer part of the bundle — moved to %s' % (p.name, was))
    stamp = getattr(game.files, 'stamp', None)
    write_json(out_dir / 'manifest.json', {
        'format': 1, 'game': game.version, 'bundle': name, 'recipe': RECIPE, 'coding': CODING, 'pages': list(pages),
        **({'lead': lead} if order != list(pages) else {}), 'game_index': stamp() if stamp else None, 'camera': one.camera, 'loops': {k: done[k] for k in keys if k in done},
        'stills': still_rec, 'refused': {k: v for k, v in report['refused'].items()},
        **framing(plan), **({'helpers': {x.who: {'camera': x.camera, **framing(x.plan)} for x in cast[1:]}} if cast[1:] else {})})
    report['loops'] = {k: {x: done[k].get(x) for x in ('frames', 'len', 'hits', 'lum', 'travel', 'trails', 'pulse')}
                       for k in keys if k in done}
    report['camera'] = one.camera
    return report


# ---------- лист на глаз

def sheet(game, name, set_dir, dst, was=None, rules_dir=RULES):
    """Лист для глаза: страница со всеми петлями связки по ударам (порядок расчёта) и стойкам, у каждой — полоса
    времени с моментами попадания, рядом — «было» (тот же ролик прежнего набора или образца), удары без своего
    движения — кадром still. dst — папка листа (для serve.py: index.html и media/)."""
    import html
    set_dir, dst = Path(set_dir), Path(dst)
    idx_path = set_dir / name / 'index.json'
    man = json.loads((set_dir / name / 'manifest.json').read_text(encoding='utf-8'))
    index = json.loads(idx_path.read_text(encoding='utf-8')) if idx_path.is_file() else None
    rules = load_rules(name, rules_dir)
    stance_names = {s['key']: (s.get('names') or {}).get('ru', s['key']) for s in stances_of(rules)}
    ru_path = ROOT / 'work' / 'site' / 'src' / 'bosses' / 'attacks.ru.json'
    ru = json.loads(ru_path.read_text(encoding='utf-8')) if ru_path.is_file() else {}
    pages = man['pages']
    attacks, seen, told = [], set(), (index or {}).get('hits') or {}
    for p in pages:                          # удары связки — объединение страниц, по порядку страниц; приёмы без числа — у которых есть запись
        for a in game.calc[p]['attacks'] + [o for o in game.calc[p].get('others') or () if o['key'] in told]:
            if a['key'] not in seen:
                seen.add(a['key'])
                attacks.append(a)
    was_dir = Path(was) / name if was else None
    was_index = None
    if was_dir and (was_dir / 'index.json').is_file():
        was_index = json.loads((was_dir / 'index.json').read_text(encoding='utf-8'))
    media = dst / 'media'
    if media.exists():
        shutil.rmtree(media)
    (media / 'now').mkdir(parents=True)
    (media / 'was').mkdir(parents=True)
    for p in (set_dir / name).iterdir():
        if p.suffix in ('.mp4', '.webp'):
            shutil.copyfile(p, media / 'now' / p.name)
    if was_dir and was_dir.is_dir():
        for p in was_dir.iterdir():
            if p.suffix in ('.mp4', '.webp'):
                shutil.copyfile(p, media / 'was' / p.name)

    def video(folder, file):
        return ('<video muted playsinline loop autoplay data-file="%s">'
                '<source src="media/%s/%s.av1.mp4" type=\'video/mp4; codecs="av01.0.05M.08"\'>'
                '<source src="media/%s/%s.h264.mp4" type=\'video/mp4; codecs="avc1.640020"\'></video>'
                % (file, folder, file, folder, file))

    def bar(length, hits):
        marks = ''.join('<i style="left:%.2f%%"></i>' % (100 * h / length) for h in hits)
        return '<div class="bar">%s</div>' % marks

    def sec(x):
        return ('%.3f' % x).rstrip('0').rstrip('.').replace('.', ',')

    rows = []
    hits = (index or {}).get('hits') or {}
    loops = man['loops']
    was_hits = (was_index or {}).get('hits') or {}
    for a in attacks:
        key = a['key']
        title = html.escape(ru.get(a['name']) or a['name'])
        rec = hits.get(key)
        cells = []
        if rec is None:
            cells.append('<div class="note">нет в index.json (связка не принята или удар без петель)</div>')
        elif 'loops' in rec:
            for lp in rec['loops']:
                old = next((x for x in (was_hits.get(key) or {}).get('loops', []) if x['stance'] == lp['stance']), None)
                have_was = old and (media / 'was' / ('%s.h264.mp4' % old['file'])).is_file()
                cells.append(
                    '<div class="cell"><div class="st">%s · %s с · попадания %s</div>'
                    '<div class="pair"><figure><div class="frame">%s</div>%s<figcaption>стало</figcaption></figure>%s</div>'
                    '<div class="file">%s</div></div>' % (
                        html.escape(stance_names.get(lp['stance'], lp['stance'])), sec(lp['len']),
                        ', '.join(sec(h) for h in lp['hits']) or '—', video('now', lp['file']), bar(lp['len'], lp['hits']),
                        ('<figure><div class="frame">%s</div>%s<figcaption>было%s</figcaption></figure>' % (
                            video('was', old['file']), bar(old['len'], old['hits']),
                            '' if (abs(old['len'] - lp['len']) < 1 / FPS and len(old['hits']) == len(lp['hits']) and all(
                                abs(x - y) <= 1 / FPS for x, y in zip(old['hits'], lp['hits'])))
                            else ' (длина или попадания другие)')) if have_was else '',
                        html.escape(lp['file'])))
        else:
            s = rec['silent']
            if s['reason'] == 'name':
                parent = next((b for b in attacks if b['key'] == s['part_of']), {'name': s['part_of']})
                cells.append('<div class="cell"><div class="st">без своего движения</div><div class="frame dim">'
                             '<img src="media/now/%s" alt=""></div><div class="note">Своего движения нет. По названию — '
                             'часть приёма «%s».</div></div>' % (s['still'], html.escape(ru.get(parent['name']) or parent['name'])))
            else:
                cells.append('<div class="cell"><div class="note">Своего движения нет; приём выбирает сервер.</div></div>')
        rows.append('<section><h2>%s <small>%s</small></h2><div class="cells">%s</div></section>' % (
            title, html.escape(key), ''.join(cells)))
    refused = man.get('refused') or {}
    head = ('<p>Связка <b>%s</b> · страницы %s · игра %s · петель %d · без своего движения %d · index.json: %s</p>' % (
        html.escape(name), ', '.join(html.escape(p) for p in pages), html.escape(man['game']), len(loops),
        sum(1 for v in hits.values() if 'silent' in v), 'есть' if index else 'нет'))
    if refused:
        head += '<p class="bad">Отказы: %s</p>' % '; '.join('%s — %s' % (html.escape(k), html.escape(v))
                                                         for k, v in refused.items())
    css = ('body{background:#15181c;color:#d8dbe0;font:14px/1.4 "Segoe UI",sans-serif;margin:16px}'
           'h1{font-size:20px}h2{font-size:16px;margin:18px 0 6px}h2 small{color:#7d8590;font-weight:400}'
           '.cells{display:flex;flex-wrap:wrap;gap:14px}.cell{background:#1e2227;padding:8px;border-radius:6px}'
           '.pair{display:flex;gap:8px}figure{margin:0}figcaption{color:#7d8590;font-size:12px}'
           '.frame{width:220px;height:220px;background:radial-gradient(closest-side,rgba(127,178,255,.07),'
           'transparent 80%),#1b1e21}.frame video,.frame img{width:100%;height:100%;object-fit:contain;'
           'object-position:bottom;display:block}.frame.dim img{opacity:.55}'
           '.bar{position:relative;height:6px;background:#3a3f46;margin:4px 0;width:220px}'
           '.bar i{position:absolute;top:-2px;width:3px;height:10px;background:#e0443a;margin-left:-1px}'
           '.st{font-weight:600;margin-bottom:4px}.file{color:#7d8590;font-size:12px}.note{color:#b9bec6;'
           'max-width:220px;font-size:13px}.bad{color:#e0776a}')
    page = ('<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8"><title>Петли ударов: %s</title>'
            '<style>%s</style></head><body><h1>Петли ударов — %s</h1>%s%s</body></html>' % (
                html.escape(name), css, html.escape(name), head, ''.join(rows)))
    dst.mkdir(parents=True, exist_ok=True)
    (dst / 'index.html').write_bytes(page.encode('utf-8'))
    return dst / 'index.html'


# ---------- запуск

def main(argv=None):
    ap = argparse.ArgumentParser(description='Петли ударов боссов из файлов установленной игры')
    ap.add_argument('--bundle', help='связки через запятую (по умолчанию — все, у которых есть правило)')
    ap.add_argument('--set', default=str(SET_ROOT), help='корень наборов (work/bestiary/boss-clips)')
    ap.add_argument('--rules', default=str(RULES), help='папка правил связок (catalog/clips-rules)')
    ap.add_argument('--dat', help='папка таблиц клиента (по умолчанию work/dat/<версия каталога>)')
    ap.add_argument('--calc', help='расчёт сайта (по умолчанию work/site/src/bosses/calc-<версия>.json)')
    ap.add_argument('--game', default=str(game_files.GAME))
    ap.add_argument('--oodle', default=str(game_files.OODLE))
    ap.add_argument('--blender', default=str(boss_pics.BLENDER))
    ap.add_argument('--work', help='рабочая папка (по умолчанию — во временной)')
    ap.add_argument('--keep', action='store_true', help='не удалять рабочую папку')
    ap.add_argument('--dry', action='store_true', help='только сказать, какие петли будут пересняты')
    ap.add_argument('--force', action='store_true', help='переснять все петли')
    ap.add_argument('--bundles-only', action='store_true', help='только bundles.json')
    ap.add_argument('--sheet', help='папка листа на глаз (index.html и media/)')
    ap.add_argument('--was', help='набор «было» для листа — папка с папкой связки внутри (например, образец '
                                  'boss-clips-sample/1.0.0.5); по умолчанию — заменённые ролики этого запуска (was/)')
    args = ap.parse_args(argv)
    files = game_files.Files(args.game, args.oodle)
    game = Game(files, args.dat or boss_pics.dat_dir(), args.calc or boss_pics.calc_path())
    set_root = Path(args.set)
    set_dir = set_root / game.version
    work = (Path(args.work) if args.work else Path(tempfile.mkdtemp(prefix='poe2-boss-clips-'))).resolve()
    work.mkdir(parents=True, exist_ok=True)
    log_f = open(work / 'log.txt', 'a', encoding='utf-8')

    def log(s):
        print(s, flush=True)
        log_f.write(s + '\n')
        log_f.flush()
    t0 = time.time()
    data, no_model = bundles(game, before=pages_before(set_dir))
    shared = sum(1 for v in data['models'].values() if len(v['pages']) > 1)
    log('game %s; index %s; pages %d, bundles %d, shared %d on %d pages; pages without a model %s (%.0f s)' % (
        game.version, files.stamp(), len(data['pages']), len(data['models']), shared,
        sum(len(v['pages']) for v in data['models'].values() if len(v['pages']) > 1), no_model, time.time() - t0))
    if not args.dry:
        set_dir.mkdir(parents=True, exist_ok=True)
        write_json(set_dir / 'bundles.json', data)
    reports = []
    if not args.bundles_only:
        names = [s for s in args.bundle.split(',') if s] if args.bundle else sorted(
            p.stem for p in Path(args.rules).glob('*.json'))
        for name in names:
            if name not in data['models']:
                log('%s: no such bundle in bundles.json' % name)
                reports.append({'bundle': name, 'why': 'нет такой связки'})
                continue
            rep = build(game, name, data['models'], set_root, work, args, Path(args.rules), log)
            reports.append(rep)
            log('%s: rendered %d, kept %d, carried %d, refused %d; index %s' % (
                name, len(rep.get('rendered', [])), len(rep.get('kept', [])), len(rep.get('carried', [])),
                len(rep.get('refused', {})), 'yes' if rep.get('index') else 'no'))
            if args.sheet and not args.dry and (set_dir / name / 'manifest.json').is_file():
                page = sheet(game, name, set_dir, Path(args.sheet), Path(args.was) if args.was else work / 'was',
                             Path(args.rules))
                log('sheet: %s' % page)
    (work / 'report.json').write_text(json.dumps({'game': game.version, 'bundles': reports}, ensure_ascii=False, indent=1,
                                                 default=str), encoding='utf-8')
    log('done in %.0f s; report %s' % (time.time() - t0, work / 'report.json'))
    if not args.keep and not args.work:
        for p in work.iterdir():
            if p.is_dir() and p.name != 'was':
                shutil.rmtree(p, ignore_errors=True)
    return reports


if __name__ == '__main__':
    main()
