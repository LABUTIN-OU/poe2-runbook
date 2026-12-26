# -*- coding: utf-8 -*-
"""Красные метки «нельзя заблокировать» у умений боссов и их невидимые помощники: файлы установленной игры → две таблицы,
которые читает calc.py.

    python -X utf8 work/site/tools/bosses/marks.py <проект> [--version В] [--out <папка>] [--other-client]

Справка игры (KeywordPopups, «Block»): «Some Skills used by Bosses cannot be blocked. These are indicated by a red glow
and audio cue during the windup of the Skill». Свечение и звук включает событие анимации с файлом из папки MARKER
(unblockable.epk). Стата base_cannot_be_blocked у такого умения может не быть — тогда про блок говорит только метка.

От умения к метке: GrantedEffects.Animation → Animation.Id (действие) → строки действия в файле .act монстра
(MonsterVarieties.ACTFiles; у стойки бывает своя строка) → анимации → их события в .ao тела (AOFiles) и его предков.
Снаряд, который по таблице GeometryTrigger пускает другое умение, вылетает из анимации того умения: метка — и его.
Рядом — из чего расчёт доказывает, что метки нет: умения, чья анимация есть в файлах (seen), всё помеченное у тела —
анимации и вещи, которые они ведут (marks), — и боссы без единого следа красных приёмов (clean). Не доказано — расчёт не
обещает и не отрицает уклонение и блок.
Имён умений здесь нет: у новой версии игры список получается заново из её файлов.

Помощники. Умение вида move_daemon само не бьёт: оно выпускает невидимого помощника, и урон наносит его умение. Кого оно
выпускает, говорит таблица MoveDaemon, а её ключ — первый столбец, без имени в схеме: в work/dat его нет, он читается из
файла клиента. Рядом — чего тело босса сыграть не может: умения, действия которых нет в его файле .act (доказательство
для приёмов, которых в игре больше нет, — ручной слой, gone).

Файлы тел. Часть статов монстра стоит не в таблицах, а в файле его тела (.ot, MonsterVarieties.BaseMonsterTypeIndex) и у
предков этого файла: у Тракса — «+35 % к урону». Отсюда — статы урона боссов и помощников (bodies). Сила взмахов — в .ao: у
каждого взмаха анимации (melee_data → damage_patterns) стоит номер набора статов умения (damage_statset_index), которым он бьёт.
Отсюда — какими наборами бьёт каждый удар вблизи (swings).

Нужны таблицы клиента work/dat/<В>/ (их читает work/dat/tools/steam_tables.py) и та же установка игры, из которой они
взяты; другая — стоп (--other-client — поправка игры, в которой таблицы те же: HOTFIX.txt папки таблиц). Ничего не
качает. Пишет в work/bestiary/gamedata/<В>/ UnblockableMarks.json.gz и Helpers.json.gz (--out — проба: в эту папку).
Правила — RULES.md, «Красная метка» и «Удары невидимых помощников»."""
import gzip
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import calc  # noqa: E402  (список боссов и вид удара — те же, что у расчёта)
from biomes import read_source  # noqa: E402
from gamedata import HELPERS, MARKS, Tables, gamedata_dir  # noqa: E402

MARKER = 'metadata/effects/spells/unblockable_marker/'     # папка метки: свечение со звуком и одно свечение
TRIGGERS = 'data/balance/geometrytrigger.datc64'           # запуски: какое умение пускает умение вида geometry_trigger
DAEMONS = 'data/balance/movedaemon.datc64'                 # какого помощника выпускает умение вида move_daemon
NO_PARENT = {'metadata/parent', 'metadata/fmtparent', 'nothing'}      # корни .ao: своих событий у них нет
# рывок (calc.CHARGE_KINDS) играет три действия подряд
CHARGE = ('ChargeStart', 'Charge', 'ChargeEnd')
# виды, которые бьют событием самой анимации (contact) или её окном урона (melee_data). На 1.0.0.5 так у 198 из 199
# умений этих видов, у которых спорить о строке не о чем (анимация одна)
BY_EVENT = calc.MELEE_KINDS | {'geometry_projectiles_attack', 'geometry_projectiles_spell'}


# --- файл действий .act ----------------------------------------------------------------------------------------------
TOKEN = re.compile(r'"[^"]*"|[{}=;]|[^\s{}=;"]+')


def parse_act(text):
    """{действие: {блок: [(анимация, [(вещь .ao, её анимация)])]}}: блок — common или имя стойки; строка «A = "x, y"» и её
    продолжения «then "z"» — подряд (их играет одно умение); «@B» — ссылка на действие B; вещь — subanim строки."""
    t = TOKEN.findall(re.sub(r'//[^\n]*', '', text)) + [''] * 3
    out, stack, pending, rows, i = {}, [], None, None, 0

    def add(names):
        rows.extend((c.strip(), []) for c in names.strip('"').split(',') if c.strip())
    while i < len(t) - 3:
        if t[i] == 'animated_object':
            pending, i = 'common', i + 2
        elif t[i] == 'stance' and t[i + 1] not in '{}=;':
            pending, i = t[i + 1], i + 2
        elif t[i] == '{':
            stack.append(pending or (stack[-1] if stack else 'common'))
            pending, i = None, i + 1
        elif t[i] == '}':
            stack = stack[:-1]
            rows, i = None, i + 1
        elif t[i + 1] == '=' and t[i + 2].startswith('"'):
            rows = out.setdefault(t[i], {}).setdefault(stack[-1] if stack else 'common', [])
            add(t[i + 2])
            i += 3
        elif t[i] == 'then' and t[i + 1].startswith('"') and rows is not None:
            add(t[i + 1])
            i += 2
        elif t[i].startswith('subanim') and t[i + 1].startswith('"') and t[i + 2].startswith('"') and rows:
            rows[-1][1].append((t[i + 1].strip('"'), t[i + 2].strip('"')))
            i += 3
        else:
            i += 1
    return out


def rows_of(acts, action, block, depth=0):
    """Строки действия в стойке block (своих нет — общие), ссылки «@Другое» раскрыты."""
    blocks = acts.get(action) or {}
    out = []
    for clip, things in blocks.get(block) or blocks.get('common') or []:
        out += rows_of(acts, clip[1:], block, depth + 1) if clip.startswith('@') and depth < 8 else [(clip, things)]
    return out


def actions_of(acts, kind, action):
    """Действия, которые играет умение: своё; у рывка — три подряд; нет своего — у удара вблизи обычная атака."""
    if kind in calc.CHARGE_KINDS:
        return [a for a in CHARGE if a in acts]
    if action in acts:
        return [action]
    return ['Melee'] if kind in calc.MELEE_KINDS and 'Melee' in acts else []


# --- тело .ao: события анимаций --------------------------------------------------------------------------------------
JSON_LIST = re.compile(r"animations\s*=\s*'(\[.*?\])'", re.S)
VIEW = re.compile(r'view_of\s*=\s*"([^"]+)"((?:\s*view_(?!of\b)\w+\s*=\s*(?:"[^"]*"|[^\s"]+))*)')


def parents(text, kind='.ao'):
    """Предки файла .ao или .ot (без корней): пути файлов."""
    flat = JSON_LIST.sub('', text)
    names = re.findall(r'^\s*extends\s+"([^"]+)"', flat, re.M)
    return [p if p.lower().endswith(kind) else p + kind for p in names if p.lower() not in NO_PARENT]


class Client:
    """Тексты файлов игры и разобранные из них действия и события. files — catalog/game_files.Files."""

    def __init__(self, files):
        self.files, self.texts, self._acts, self._clips = files, {}, {}, {}

    def read(self, paths):
        """Прочесть файлы (и предков .ao и .ot) по порядку пакетов игры: пакет распаковывается один раз."""
        todo = set(paths) - set(self.texts)
        while todo:
            for p in sorted(todo, key=self.files.where):
                try:
                    self.texts[p] = self.files.text(p)
                except KeyError:
                    raise SystemExit('в игре нет файла %s — метки не прочесть' % p)
            todo = {b for p in todo if p.lower().endswith(('.ao', '.ot'))
                    for b in parents(self.texts[p], p[-3:].lower())} - set(self.texts)

    def acts(self, path):
        if path not in self._acts:
            self._acts[path] = parse_act(self.texts[path])
        return self._acts[path]

    def chain(self, path, seen=()):
        """Тексты тела: предки, потом оно само."""
        out = []
        for p in parents(self.texts[path], path[-3:].lower()):
            if p not in seen:
                out += self.chain(p, tuple(seen) + (path,))
        return out + [self.texts[path]]

    def clips(self, path):
        """{анимация: {'at': [время метки, с], 'hit': бьёт ли она сама, 'things': [(время, вещь .ao, её анимация)]}}.
        Отрезок view_of берёт события своей анимации-источника в своём окне (кроме исключённых видов)."""
        if path not in self._clips:
            events, melee, views = {}, set(), {}
            for text in self.chain(path):
                for m in JSON_LIST.finditer(text):
                    for a in json.loads(m.group(1)):
                        if isinstance(a, dict) and a.get('name'):
                            events.setdefault(a['name'], []).extend(e for e in a.get('events') or [] if isinstance(e, dict))
                            if a.get('melee_data'):
                                melee.add(a['name'])
                for m in VIEW.finditer(JSON_LIST.sub('', text)):
                    keys = {}
                    for k, v in re.findall(r'view_(\w+)\s*=\s*("[^"]*"|[^\s"]+)', m.group(2)):
                        keys.setdefault(k, []).append(v.strip('"'))
                    if keys.get('name'):
                        views[keys['name'][0]] = (m.group(1), keys)
            out = {name: self._sum(ev, name in melee) for name, ev in events.items()}
            for name, (base, keys) in views.items():
                lo = float((keys.get('begin') or [0])[0]) / 1000
                hi = float(keys['end'][0]) / 1000 if keys.get('end') else float('inf')
                skip = {x if x.endswith('Type') else x + 'Type' for x in keys.get('exclude_event') or ()}
                inside = [dict(e, time=when(e) - lo) for e in events.get(base, ()) if lo <= when(e) < hi
                          and e.get('type') not in skip]
                out[name] = self._sum(inside + events.get(name, []), base in melee or name in melee)
            self._clips[path] = out
        return self._clips[path]

    def swings(self, path):
        """{анимация: [номер набора статов у каждого её взмаха]} (melee_data → damage_patterns → damage_statset_index; поля нет
        — 0, главный набор). Своя запись анимации важнее, чем у предка; отрезок view_of берёт взмахи анимации-источника,
        которые начинаются в его окне. Взмахов нет — анимации в ответе нет."""
        own, views = {}, {}
        for text in self.chain(path):
            for m in JSON_LIST.finditer(text):
                for a in json.loads(m.group(1)):
                    if isinstance(a, dict) and a.get('name') and a.get('melee_data'):
                        own[a['name']] = [((p.get('key_frames') or [[0]])[0][0], p.get('damage_statset_index') or 0)
                                          for p in a['melee_data'].get('damage_patterns') or []]
            for m in VIEW.finditer(JSON_LIST.sub('', text)):
                keys = dict(re.findall(r'view_(name|begin|end)\s*=\s*"?([^\s"]+)', m.group(2)))
                if keys.get('name'):
                    views[keys['name']] = (m.group(1), float(keys.get('begin', 0)) / 1000, float(keys.get('end', 'inf')) / 1000)
        out = {name: [i for _t, i in rows] for name, rows in own.items()}
        for name, (base, lo, hi) in views.items():
            out[name] = [i for t, i in own.get(base, ()) if lo <= t < hi] + out.get(name, [])
        return {name: got for name, got in out.items() if got}

    @staticmethod
    def _sum(events, melee):
        things = [(round(when(e), 2), e.get('filename') or e.get('ao_type') or '', e.get('animation')) for e in events]
        return {'at': sorted({t for t, f, _a in things if f.lower().startswith(MARKER)}),
                'hit': melee or any(e.get('name') == 'contact' for e in events),
                'things': [x for x in things if x[1].lower().endswith('.ao') and not x[1].lower().startswith(MARKER)]}


def when(event):
    return float(event.get('time') or 0)


NOTHING = {'at': [], 'hit': False, 'things': []}


# --- файл тела .ot: статы самого монстра -----------------------------------------------------------------------------
STATS = re.compile(r'^[ \t]*Stats\s*\{([^{}]*)\}', re.M)
STAT = re.compile(r'^\s*(?:set_)?(\S+)\s*=\s*(-?\d+(?:\.\d+)?)\s*$', re.M)


def object_of(path):
    """Файл тела разновидности (MonsterVarieties.BaseMonsterTypeIndex). У огненной статуи Хади путь записан дважды подряд —
    берётся последний."""
    return 'Metadata/' + path.split('Metadata/')[-1] + '.ot' if path else ''


def body_stats(texts):
    """Статы урона из блоков Stats файла тела: {стат: значение}. texts — предки, потом он сам: своё значение важнее, чем у
    предка (так сказано в самой игре: bossbase.ot, «will be overridden in the ots»). «set_» — «установить», не часть имени."""
    out = {}
    for text in texts:
        for block in STATS.findall(text):
            block = re.sub(r'/\*.*?\*/|//[^\n]*', '', block, flags=re.S)
            out.update((k, float(v) if '.' in v else int(v)) for k, v in STAT.findall(block))
    return {k: v for k, v in sorted(out.items()) if 'damage' in k}


# --- чья метка -------------------------------------------------------------------------------------------------------
def whose(kind, blocks):
    """Метка — этого умения? blocks — {стойка: [(анимация, её сводка)]} всех строк его действия. True — да, False — нет,
    None — файлы не говорят.
    В одной стойке все анимации строки — этого умения: метка хоть у одной — его. Стойки: какую выбирает бой, в файлах
    клиента нет, а действие бывает общим у разных приёмов (одна стойка — один, другая — другой). Метка во всех стойках —
    его; не во всех — решает событие удара: умение вида BY_EVENT не играет строку без него, если есть строка с ним."""
    if kind in BY_EVENT:
        with_hit = {b: rows for b, rows in blocks.items() if any(c['hit'] for _n, c in rows)}
        blocks = with_hit or blocks
    got = {any(c['at'] for _n, c in rows) for rows in blocks.values()}
    return got.pop() if len(got) == 1 else None if got else False


def collect(client, monsters, skills):
    """monsters — {id монстра: (файл .act, файл .ao)}, skills(id монстра) — [(id умения, вид, действие или None)].
    -> ({монстр: {умение: {'own', 'action', 'rows': {стойка: [[анимация, [времена метки], бьёт ли]]}}}} — только умения, у
    которых метка есть хоть в одной строке; {монстр: умения, чья анимация известна}: строки действия есть, и каждая — среди
    событий тела; [(монстр, умение, анимация, время, вещь, её анимация)] — вещи, которые ведут анимации)."""
    client.read({p for pair in monsters.values() for p in pair})
    out, seen, held = {}, {}, []
    for mid, (act, body) in monsters.items():
        acts, clips = client.acts(act), client.clips(body)
        out[mid], seen[mid] = {}, set()
        for sid, kind, action in skills(mid):
            played = actions_of(acts, kind, action)
            blocks = {b: [(c, clips.get(c, NOTHING), things) for a in played for c, things in rows_of(acts, a, b)]
                      for b in sorted({b for a in played for b in acts[a]})}
            names = [c for rows in blocks.values() for c, _s, _t in rows]
            if names and all(c in clips for c in names):
                seen[mid].add(sid)
            for rows in blocks.values():
                for c, s, things in rows:
                    held += [(mid, sid, c, t, obj, anim) for t, obj, anim in s['things'] + [(0.0,) + x for x in things]]
            if any(s['at'] for rows in blocks.values() for _c, s, _t in rows):
                out[mid][sid] = {
                    'own': whose(kind, {b: [(c, s) for c, s, _t in rows] for b, rows in blocks.items()}),
                    'action': ' + '.join(played),
                    'rows': {b: [[c, s['at'], s['hit']] for c, s, _t in rows] for b, rows in blocks.items()}}
    return out, seen, sorted(set(held), key=str)


def blows(client, act, body, skills):
    """{умение вида «удар вблизи»: [номера наборов статов, которыми бьют его взмахи]} — по всем анимациям его действия во всех
    стойках. Анимация без взмахов бьёт событием, главным набором (0). Строк действия нет — умения в ответе нет: чем оно
    бьёт, файлы не говорят."""
    acts, swings, out = client.acts(act), client.swings(body), {}
    for sid, kind, action in skills:
        if kind in calc.MELEE_KINDS:
            played = actions_of(acts, kind, action)
            names = {c for a in played for b in acts[a] for c, _things in rows_of(acts, a, b)}
            if names:
                out[sid] = sorted({i for c in names for i in swings.get(c, [0])})
    return out


def launch_table(raw, seen, at=4, path=TRIGGERS):
    """{номер запуска: строка таблицы, на которую он ссылается}: у geometry_trigger — GrantedEffects, что он пускает, у
    move_daemon — MonsterVarieties, кого он выпускает. Номер — первый столбец файла, он же SkillID умения-запуска (в схеме
    столбец без имени, в work/dat его нет); ссылка — с байта at. Она есть и в work/dat (seen): столбец файла сверяется с
    ней, не сошёлся — файл устроен иначе, стоп."""
    count = int.from_bytes(raw[:4], 'little')
    width = (raw.index(b'\xbb' * 8) - 4) // max(count, 1)
    rows = [raw[4 + i * width:4 + (i + 1) * width] for i in range(count)]
    numbers = [int.from_bytes(r[:4], 'little') for r in rows]
    refs = [None if r[at:at + 8] == b'\xfe' * 8 else int.from_bytes(r[at:at + 8], 'little') for r in rows]
    if refs != seen or len(set(numbers)) != count:
        raise SystemExit('%s устроен не так, как раньше: кто кого пускает, не прочесть — стоп' % path)
    return {n: r for n, r in zip(numbers, refs) if r is not None}


def unplayed(client, monsters, skills):
    """{монстр: {умение: его действие}} — действия, которых нет в файле действий монстра: сыграть их его тело не может.
    Само по себе это ещё не «приёма нет»: приём может играть другое тело босса (волк графа Жеонора) или пускать событие
    чужой анимации («Буря костей» Азинии)."""
    return {mid: {sid: action for sid, _kind, action in skills(mid) if action and action not in client.acts(act)}
            for mid, (act, _body) in monsters.items()}


def by_launch(found, seen, launch):
    """Метка запуска — и у того, что он пускает (launch — [(монстр, запуск, что пускает)]); запись получает 'by' — имя
    запуска. Своя метка сильнее неясной, неясная — чужой; запуск, который пускает запуск, передаёт метку дальше. Известна
    анимация запуска — известна и та, из которой вылетает пущенное."""
    rank = {False: 0, None: 1, True: 2}

    def level(mid, sid):
        return rank[found[mid][sid]['own']] if sid in found[mid] else 0
    up = True
    while up:
        up = [x for x in launch if level(x[0], x[1]) > level(x[0], x[2])]
        for mid, start, sid in up:
            found[mid][sid] = dict(found[mid][start], by=start)
    up = True
    while up:
        up = [(mid, sid) for mid, start, sid in launch if start in seen[mid] and sid not in seen[mid]]
        for mid, sid in up:
            seen[mid].add(sid)


def body_of(client, mid, acts, bodies):
    """(файл действий, файл тела) монстра. Тел несколько — облики, какой из них встанет, решает игра (лоза Сгнившего друида:
    четыре): годится любой, когда события анимаций у всех одни и те же. Иначе — стоп: разобрать, какой из них бой берёт."""
    if len(bodies) > 1:
        client.read(bodies)
    if len(acts) != 1 or not bodies or any(client.clips(b) != client.clips(bodies[0]) for b in bodies[1:]):
        raise SystemExit('%s: файлов действий %d, тел %d, ждали по одному (или тела с одними и теми же событиями) — разобрать, '
                         'какой из них бой берёт' % (mid, len(acts), len(bodies)))
    return acts[0], bodies[0]


def marked(client, monsters):
    """Всё красное у тела монстра: его анимации с меткой и вещи с меткой, которые ведут его анимации (вещь — своим файлом)."""
    bodies = {mid: client.clips(body) for mid, (_act, body) in monsters.items()}
    things = {mid: {x[1] for c in clips.values() for x in c['things']} for mid, clips in bodies.items()}
    there = {obj for obj in set().union(*things.values()) if client.files.has(obj)}
    client.read(there)
    red = {obj for obj in there if any(c['at'] for c in client.clips(obj).values())}
    return {mid: sorted([name for name, c in clips.items() if c['at']] + list(things[mid] & red))
            for mid, clips in bodies.items()}


def clean(red, stats):
    """Монстры, у которых нет ни одного следа красных приёмов: ни метки (red — marked), ни стата «блок не берёт» у умений
    (stats(id монстра) — их статы). Стат есть, а метки не видно (на 1.0.0.5 так у 8 монстров) — по меткам этого тела
    судить нельзя."""
    return sorted(mid for mid, names in red.items() if not names and not any(calc.NO_BLOCK in keys for keys in stats(mid)))


def on_things(client, held):
    """Метки на вещах, которые анимация ставит на тело или ведёт с ним (облик гориллы у Итзары):
    [(монстр, умение, анимация, время от её начала, вещь)]. В расчёт они не идут: вещь горит за тот удар, который следует
    за меткой, а это часто другое умение (его пускает событие той же анимации)."""
    paths = {obj for _m, _s, _c, _t, obj, _a in held if client.files.has(obj)}
    client.read(paths)
    out = []
    for mid, sid, clip, t, obj, anim in held:
        if obj in paths:
            clips = client.clips(obj)
            for name in ([anim] if anim else clips):
                out += [(mid, sid, clip, round(t + at, 2), obj) for at in clips.get(name, NOTHING)['at']]
    return sorted(set(out))


# --- главное ---------------------------------------------------------------------------------------------------------
class GameFiles:
    """catalog/game_files.Files с местом файла в пакетах: по нему файлы читаются подряд."""

    def __init__(self, root):
        sys.path.insert(0, str(Path(root) / 'catalog'))
        import game_files
        self.lib, self.files = game_files, game_files.Files()
        self.get, self.text, self.has, self.stamp = self.files.get, self.files.text, self.files.has, self.files.stamp

    def where(self, path):
        got = self.files._find(self.files.main, self.lib.path_hash(path))
        return got[:2] if got else ('', 0)


def same_client(folder, stamp):
    """Таблицы work/dat/<В> взяты из этой установки игры? None — да, иначе — что не так."""
    text = (folder / 'SOURCE.txt').read_text(encoding='utf-8')
    m = re.search(r'индекс пакетов (\d+) байт от (\d{4}-\d\d-\d\d \d\d:\d\d)', text)
    now = '%d байт от %s' % (stamp['size'], time.strftime('%Y-%m-%d %H:%M', time.localtime(stamp['mtime'])))
    was = '%s байт от %s' % m.groups() if m else 'не назван'
    return None if was == now else 'индекс пакетов у таблиц — %s, у игры на диске — %s' % (was, now)


def client_table(folder, sizes, name):
    """Таблица клиента work/dat/<В>/<name>.json.gz: ширина строки сошлась со схемой и строк столько, сколько прочли."""
    with gzip.open(folder / (name + '.json.gz'), 'rt', encoding='utf-8') as f:
        rows = json.load(f)
    if sizes.get(name) != len(rows):
        raise SystemExit('%s: в SOURCE.txt нет среди таблиц, у которых ширина сошлась, или строк не столько — стоп' % name)
    return rows


def main(argv):
    root = Path(argv[0]).resolve()
    version = argv[argv.index('--version') + 1] if '--version' in argv else \
        (root / 'catalog' / 'data' / 'current.txt').read_text(encoding='utf-8').strip()
    version = version[:-len('-early')] if version.endswith('-early') else version
    folder = root / 'work' / 'dat' / version
    if not (folder / 'SOURCE.txt').is_file():
        raise SystemExit('нет таблиц клиента %s: их читает work/dat/tools/steam_tables.py' % folder)
    files = GameFiles(root)
    other = same_client(folder, files.stamp())
    if other and '--other-client' not in argv:
        raise SystemExit('игра на диске не та, из которой взяты таблицы %s (%s): сначала steam_tables.py; таблицы в ней '
                         'те же — ключ --other-client' % (folder, other))
    sizes = read_source(folder)[0]
    beings = client_table(folder, sizes, 'MonsterVarieties')
    varieties = {r['Id']: r for r in beings}
    actions = [r['Id'] for r in client_table(folder, sizes, 'Animation')]
    granted = client_table(folder, sizes, 'GrantedEffects')
    action_of = {r['Id']: actions[r['Animation']] if r['Animation'] is not None else None for r in granted}
    launched = launch_table(files.get(TRIGGERS), [r['GrantedEffect'] for r in client_table(folder, sizes, 'GeometryTrigger')])
    starts = {r['Id']: granted[launched[r['SkillID']]]['Id'] for r in granted if r['SkillID'] in launched}
    kinds = [r['Id'] for r in client_table(folder, sizes, 'ActiveSkills')]
    sent = launch_table(files.get(DAEMONS), [r['MonsterVarietiesKeys'] for r in client_table(folder, sizes, 'MoveDaemon')],
                        24, DAEMONS)
    helpers = {r['Id']: beings[sent[r['SkillID']]]['Id'] for r in granted if r['ActiveSkill'] is not None
               and kinds[r['ActiveSkill']] == 'move_daemon' and r['SkillID'] in sent}

    T = Tables(version, root)
    manual = json.loads((root / 'work' / 'site' / 'src' / 'bosses' / 'manual.json').read_text(encoding='utf-8'))
    bosses = dict.fromkeys(mid for row in calc.boss_list(T, manual, calc.program_languages(root), root)
                           for mid in row['ids'] if T.variety(mid))
    # напарник босса, которого игрок видит, — такой же боец со своими приёмами: спрашивают о нём всё то же, что о боссе
    bosses.update(dict.fromkeys(p['who'] for p in manual.get('partners') or () if T.variety(p['who'])))
    # помощник, которого ставит сцена боя, и тот, чьей рукой бьёт умение босса (hands), бьют из своего тела: метка бывает и на нём
    ids = {**bosses, **dict.fromkeys(s['who'] for k in ('scene', 'hands') for s in manual.get(k) or () if T.variety(s['who']))}
    client = Client(files)
    monsters = {mid: body_of(client, mid, varieties[mid]['ACTFiles'], varieties[mid]['AOFiles']) for mid in ids}
    effects = {mid: [T.effect(e) for e in dict.fromkeys(T.variety(mid)['GrantedEffects'] or []) if e is not None]
               for mid in ids}
    skills = {mid: [(x['id'], x['skill'], action_of[x['id']]) for x in effects[mid]] for mid in ids}
    found, seen, held = collect(client, monsters, skills.get)
    launch = [(mid, x['id'], starts[x['id']]) for mid in ids for x in effects[mid] if x['skill'] == 'geometry_trigger'
              and starts.get(x['id']) in {y['id'] for y in effects[mid]}]
    by_launch(found, seen, launch)
    red = marked(client, monsters)
    empty = clean(red, lambda mid: [calc.set_keys(x) for x in effects[mid]])
    # файлы тел — у боссов и у всех, кого в игре выпускают или ставят помощником
    objects = {mid: object_of(varieties[mid]['BaseMonsterTypeIndex']) for mid in dict.fromkeys([*ids, *helpers.values()])}
    lost = [mid for mid, path in objects.items() if not files.has(path)]
    client.read(path for mid, path in objects.items() if mid not in lost)
    bodies = {mid: {} if mid in lost else body_stats(client.chain(path)) for mid, path in objects.items()}

    body = {'game': version, 'client': files.stamp(), 'marker': MARKER, 'monsters': found,
            'marks': red, 'seen': {mid: sorted(sids) for mid, sids in seen.items()}, 'clean': empty}
    aids = {'game': version, 'client': files.stamp(), 'helpers': helpers,
            'unplayed': unplayed(client, {mid: monsters[mid] for mid in bosses}, skills.get), 'bodies': bodies,
            'swings': {mid: blows(client, *monsters[mid], skills[mid]) for mid in ids}}
    out = Path(argv[argv.index('--out') + 1]).resolve() if '--out' in argv else gamedata_dir(root, version)
    out.mkdir(parents=True, exist_ok=True)
    for name, data in ((MARKS, body), (HELPERS, aids)):
        raw = json.dumps(data, ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode('utf-8')
        with open(out / name, 'wb') as fh:
            with gzip.GzipFile(filename=name[:-3], mode='wb', fileobj=fh, mtime=0, compresslevel=9) as gz:
                gz.write(raw)

    # отчёт: только то, от чего зависит обещание «блок» (вид — удар вблизи или снаряд, без других фактов)
    strike = {(mid, x['id']) for mid in ids for x in effects[mid]
              if calc.fact_of(calc.set_keys(x), x['skill']) == 'strike'}
    rows = [(mid, sid, r) for mid, got in found.items() for sid, r in got.items()]
    print('красные метки %s: монстров %d, умений с меткой %d; анимация известна у %d умений из %d; без следа красных приёмов '
          '%d монстров' % (version, len(found), len(rows), sum(map(len, seen.values())), sum(map(len, effects.values())),
                           len(empty)))

    def short(mid):
        return mid.rsplit('/', 1)[-1]
    for title, own in (('уклонение и блок не спасают, хотя стата нет', True), ('метка в другой стойке — чужая', False),
                       ('НЕЯСНО, чья метка, — про уклонение и блок «не найдено»', None)):
        part = [(mid, sid, r) for mid, sid, r in rows if (mid, sid) in strike and r['own'] is own]
        print('%s: %d' % (title, len(part)))
        for mid, sid, r in part:
            print('  %s %s%s: %s' % (short(mid), sid, ' (его пускает %s)' % r['by'] if 'by' in r else '', '; '.join('%s %s%s%s' % (
                b, c, ', удар' if hit else ', удара нет', ', метка %s с' % at if at else '')
                for b, clips in r['rows'].items() for c, at, hit in clips)))
    things = [x for x in on_things(client, [h for h in held if h[:2] in strike])]
    print('метка на вещи, которую ведёт анимация (в расчёт не идёт — посмотреть, за какой удар она горит): %d' % len(things))
    for mid, sid, clip, t, obj in things:
        print('  %s %s: %s, %s с, %s' % (short(mid), sid, clip, t, obj.rsplit('/', 1)[-1]))
    # снаряд пускает событие чужой анимации: своей у него нет, а чья это анимация, ни в одной таблице клиента не записано
    known = {(mid, sid) for mid, _start, sid in launch}
    alone = [mid for mid in ids for sid, kind, action in skills[mid] if (mid, sid) in strike - known
             and not actions_of(client.acts(monsters[mid][0]), kind, action)]
    print('снаряды и удары вблизи, у которых нет ни своей анимации, ни записи о запуске: %d; из них у босса есть анимации с '
          'меткой — проверить не по чему: %d' % (len(alone), sum(bool(red[mid]) for mid in alone)))
    ours = [x['id'] for mid in bosses for x in effects[mid] if x['skill'] == 'move_daemon']
    print('невидимые помощники: умений, которые их выпускают, — %d (у боссов раздела %d, без строки в таблице игры %d); '
          'умений, действия которых у босса нет, — %d' % (len(helpers), len(ours), sum(e not in helpers for e in ours),
                                                          sum(map(len, aids['unplayed'].values()))))
    rare = {}
    for mid, got in bodies.items():
        for stat in got.items():
            rare.setdefault(stat, []).append(mid)
    rare = {stat: mids for stat, mids in rare.items() if stat[0] not in calc.BODY_IGNORE}
    print('файлы тел: %d, своих статов урона — %d; файла в игре нет: %s' % (
        len(bodies), len(rare), ', '.join(map(short, lost)) or '—'))
    for (stat, value), mids in sorted(rare.items()):
        print('  %s = %s%s: %s' % (stat, value, '' if stat == calc.INCREASED else ' (формулы его не знают: число под сомнением)',
                                   ', '.join(map(short, mids))))
    print('удары вблизи, чьи взмахи бьют не только главным набором статов: %d' % sum(
        used != [0] for got in aids['swings'].values() for used in got.values()))
    print('таблицы: %s, %s' % (out / MARKS, out / HELPERS))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
