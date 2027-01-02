# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Частицы прежнего формата версий 2–4 — файлы .pet, которые начинаются строкой «version N».

Такие файлы игра рисует новым движком: каждое старое правило (движение, поворот, отражение, чем частица повёрнута к камере, где она
рождается) у неё записано отдельным графом в metadata/enginegraphs/gpuparticles/conversion. Здесь те же правила короткими формулами;
с самими графами их сверяет work/bestiary/hit-clips-pit/tools/old_rules.py — его и стоит запустить после обновления игры.
Файлы без строки version читает и ведёт boss_fx.py своими, более простыми правилами: по ним сняты уже принятые боссы.
Оси — игры (z вниз), векторы — строки, матрица умножается справа."""
import math
import re

import numpy as np

import effect_draw as D
import effect_graph as G

ROW = 240                                       # на столько ровных частей приводится кривая
KNOTS = 96                                      # на столько частей делится жизнь частицы, чтобы сложить её путь
MIX = {'AdditiveBlend': 'Additive', 'DownScaledAdditiveBlend': 'DownScaledAdditive'}      # способы смешивания называются иначе, чем у материалов
WORLD = math.radians(25.0)                      # камера игры смотрит вдоль x + y мира, петли сняты на 25° в сторону: оси мира у них повёрнуты
UP, EAST, AHEAD = np.array([0.0, 0.0, -1.0]), np.array([math.cos(WORLD), math.sin(WORLD), 0.0]), np.array([-math.sin(WORLD), math.cos(WORLD), 0.0])
LIFT = 15.0                                     # плоские частицы лежат на полу, а земля в игре неровная — они видны в её впадинах; у ровного пола съёмки они подняты над ним
BORN = 1.5 / 60                                 # испускатель виден со второго кадра игры: частицам к первому показу 25 мс, как и в новом формате


def over(row, x):
    """Ряд ровных точек (или одно число) в доле жизни x."""
    a = np.atleast_1d(np.asarray(row, float))
    if len(a) == 1:
        return a[0]
    t = np.linspace(0.0, 1.0, len(a))
    return np.interp(x, t, a) if a.ndim == 1 else np.array([np.interp(x, t, a[:, i]) for i in range(a.shape[1])])


# ---------- файл

def read(text, version, bend=False):
    """Испускатели: вместо семи чисел — кривые с ключами (как у лент), цвет — четыре кривые вместе или четырьмя строками под своим
    именем. Кривые приведены к ровной сетке и читаются over."""
    even = np.linspace(0.0, 1.0, ROW + 1)
    out = []
    for block in re.findall(r'^\{\s*$(.*?)^\}', text, re.S | re.M):
        e, below = {'mesh_filename': '', 'kind': 'PointEmitter', 'version': version}, None
        for line in block.splitlines():
            w = line.split()
            if not w:
                continue
            curve = D.trail_curve([x.strip('"') for x in (w if w[0].isdigit() else w[1:])], bend) if len(w) > 3 else None
            if curve:
                rows = np.stack([np.interp(even, *c) for c in curve], 1)
                if w[0].isdigit():
                    e.setdefault(below, []).append(rows[:, 0])
                else:
                    e[w[0]] = rows if rows.shape[1] > 1 else rows[:, 0]
            elif len(w) == 1 and w[0].startswith('"'):
                e['material'] = w[0].strip('"')
            elif len(w) == 1 and w[0].endswith('Emitter'):
                e['kind'] = w[0]
            elif len(w) == 1:
                below = w[0]
            elif w[0] == 'lock_mode':                          # девять пометок подряд, а не число
                e[w[0]] = w[1]
            else:
                try:
                    v = [float(x) for x in w[1:]]
                except ValueError:
                    v = [' '.join(w[1:]).strip('"')]
                e[w[0]] = v if len(v) > 1 else v[0]
        for k in ('colour', 'emit_colour'):
            if isinstance(e.get(k), list):
                e[k] = np.stack(e[k], 1)
        e['blend_type'] = MIX.get(e.get('blend_mode') or e.get('blend_type'), e.get('blend_mode') or e.get('blend_type'))
        e['rotation_locked'] = float(e.get('rotation_lock_type') == 'Velocity')
        if e.get('material'):
            out.append(e)
    return out


# ---------- рождение

def births(e, until, slow=1.0, again=None):
    """Когда рождаются частицы: первая — сразу, дальше — по одной на каждую единицу, набранную кривой «частиц в секунду»; бесконечный
    испускатель повторяет свою кривую, пока его не выключат (until, с). emit_interval — сколько он работает, сколько молчит и через
    сколько включается (числа — парами «от и до»); в версии 2 вместо третьей пары — начинает ли он с молчания. slow — во сколько раз испускатель растянут под свой объект, again — через сколько секунд он начинает заново."""
    whole = max(float(e['emitter_duration']), 1e-4) * slow
    if again and until > again + 1e-6 and not e.get('is_infinite'):
        one = births(e, min(again, until), slow)
        return [k * again + b for k in range(int(math.ceil(until / again - 1e-6))) for b in one if k * again + b < until]
    last = until if e.get('is_infinite') else min(whole, until)
    if last <= 0 or not np.max(e['particles_per_second']) > 0:
        return []
    n = max(int(math.ceil(last * 240)), 16)
    mid = (np.arange(n) + 0.5) * last / n
    due = np.concatenate([[0.0], np.cumsum(over(e['particles_per_second'], mid % whole / whole)) * last / n / slow])
    out = np.interp(np.arange(max(int(math.ceil(due[-1] - 1e-6)), 1)), due, np.linspace(0.0, last, n + 1))
    beat = np.atleast_1d(e.get('emit_interval', 0.0))
    if len(beat) in (5, 6):
        on, off, wait = beat[0], beat[2], beat[4] if len(beat) == 6 else beat[2] if beat[4] else 0.0
        out = out + wait
        out = out[(out < max(last, wait + 1e-6)) & ((out - wait) % (on + off) < on if off > 0 else True)]
    return list(out)


def cone(way, wide, rnd):
    """Направление наугад вокруг way: отклонение — поровну от нуля до wide (рад). Направления нет (кости в эту секунду совпали) — куда угодно."""
    if np.linalg.norm(way) < 1e-9:
        way, wide = UP, math.pi
    way = way / np.linalg.norm(way)
    side = np.cross(way, [1.0, 0.0, 0.0] if abs(way[0]) < 0.999 else [0.0, 1.0, 0.0])
    side /= np.linalg.norm(side)
    turn, lean = rnd.random() * 2 * math.pi, rnd.random() * min(max(wide, 0.0), 2 * math.pi)
    return way * math.cos(lean) + (side * math.cos(turn) + np.cross(way, side) * math.sin(turn)) * math.sin(lean)


def birth(kind, bones, rnd, wide=0.0, k=0, step=0.0):
    """Где рождается частица и куда для неё «вдоль». wide — раствор конуса, k — её номер, step — distribute_distance: частицы не наугад,
    а через равный шаг. Точка — у первой кости, а без второй летит куда угодно; линия — поровну по длине; круг задан точкой, серединой
    и второй точкой: рождаются на ободе и наружу; шар — серединой и точкой на нём: всегда на поверхности, SphereSurface — внутрь; столб —
    серединой пола и углом: внутри и от оси."""
    bones = [np.asarray(b, float) for b in bones]
    a = bones[0]
    if kind == 'PointEmitter' or len(bones) < 2:
        return a, cone(bones[1] - a, wide, rnd) if len(bones) > 1 else cone(UP, math.pi, rnd)
    if kind == 'LineEmitter':
        far = np.concatenate([[0.0], np.cumsum([np.linalg.norm(q - p) for p, q in zip(bones, bones[1:])])])
        at = (k * step) % max(far[-1], 1e-9) if step else rnd.random() * far[-1]
        i = min(int(np.searchsorted(far, at, side='right')) - 1, len(bones) - 2)
        way = bones[i + 1] - bones[i]
        return bones[i] + way * (at - far[i]) / max(far[i + 1] - far[i], 1e-9), cone(way, wide, rnd)
    turn = (k * step) % (2 * math.pi) if step else rnd.random() * 2 * math.pi
    if kind == 'CircleEmitter' and len(bones) > 2:
        way = (bones[2] - bones[1]) * math.cos(turn) + (a - bones[1]) * math.sin(turn)
        return bones[1] + way, cone(way, wide, rnd)
    span = bones[1] - a
    if kind == 'CylinderEmitter':
        way = np.array([math.sin(turn), math.cos(turn), 0.0])
        return a + way * math.hypot(*span[:2]) * math.sqrt(rnd.random()) + [0.0, 0.0, span[2] * rnd.random()], way
    if kind in ('SphereEmitter', 'SphereSurfaceEmitter'):
        high = rnd.random() * 2 - 1
        way = np.array([math.cos(turn) * math.sqrt(1 - high * high), math.sin(turn) * math.sqrt(1 - high * high), high])
        return a + way * np.linalg.norm(span), cone(way, wide, rnd) if kind == 'SphereEmitter' else -way
    raise ValueError('испускатель прежнего формата %s с %d костями — такого ещё не было' % (kind, len(bones)))


# ---------- как частица стоит

def across(n):
    """Две оси поперёк направлений n (строки)."""
    x = G.unit(np.cross(n, np.where(1.0 - np.abs(n[:, 2:]) < 1e-4, AHEAD, -UP)))
    return x, np.cross(x, n)


def card_axes(face, way, pos, camera):
    """Оси спрайта: вправо, вниз по картинке и лицо — n×3 каждая. way — скорость, если он повёрнут по движению, иначе None: тогда «вниз
    по картинке» смотрит туда, куда частица летит."""
    each = lambda *v: np.tile(np.asarray(v, float), (len(pos), 1))
    if face in ('FaceCamera', 'ZLock'):
        n = G.unit(np.asarray(camera.pos, float) - pos)
        if face == 'FaceCamera':
            x = G.unit(np.cross(np.asarray(camera.up, float)[None], n))
            y = -G.unit(np.cross(n, x))
        else:                                                  # стоит столбом и поворачивается к камере вокруг него
            y = each(*UP)
            x = G.unit(np.cross(n, y))
            n = np.cross(x, y)
        if way is not None:
            a, b = (way * x).sum(1, keepdims=True), (way * y).sum(1, keepdims=True)
            long = np.maximum(np.hypot(a, b), 1e-12)
            x, y = (x * b - y * a) / long, (x * a + y * b) / long
        return x, y, n
    if way is None:
        return {'XYLock': (each(*EAST), each(*AHEAD), each(*UP)), 'XZLock': (each(*EAST), each(*UP), each(*AHEAD)),
                'YZLock': (each(*AHEAD), each(*UP), each(*EAST))}[face]
    if face == 'XYLock':                                       # на полу, вдоль движения
        flat = way * [1.0, 1.0, 0.0]
        y = G.unit(np.where(np.abs(flat).max(1, keepdims=True) < 1e-9, AHEAD, flat))
        return np.cross(UP, y), y, each(*UP)
    v = G.unit(way)
    perp = np.where(1.0 - np.abs(v[:, 2:]) < 0.1, AHEAD, UP)
    if face == 'XZLock':                                       # лицом по движению
        x = np.cross(perp, v)
        return x, np.cross(v, x), v
    n = np.cross(perp, v)
    return np.cross(n, v), v, n


def mesh_axes(face, way, pos, camera):
    """Куда смотрят оси x, y и z сетки — n×3×3, строки. У сеток, запертых в плоскость пола, это зеркало: так записано у игры."""
    each = lambda *rows: np.tile(np.array(rows, float), (len(pos), 1, 1))
    if way is None and face in ('XYLock', 'XZLock', 'YZLock'):
        return {'XYLock': each(EAST, -UP, AHEAD), 'XZLock': each(EAST, AHEAD, -UP), 'YZLock': each(-UP, EAST, AHEAD)}[face]
    if face in ('FaceCamera', 'ZLock'):
        c = pos - np.asarray(camera.pos, float)
        c = G.unit(c if face == 'FaceCamera' else c * [1.0, 1.0, 0.0])
        if way is None:
            x, y = across(c)
            return np.stack([x, c, y], 1)
        m = G.unit(-way)
        return np.stack([np.cross(c, m), c, m], 1)
    n = G.unit(-way)
    x, y = across(n)
    return np.stack({'XYLock': (x, y, n), 'XZLock': (x, n, y), 'YZLock': (y, x, n)}[face], 1)


def tumble(angle, solid):
    """Поворот частицы без своей плоскости: вокруг всех трёх осей на один и тот же угол."""
    n = len(angle)
    turn = lambda axis, a: G.quat_axis(np.tile(np.asarray(axis, float), (n, 1)), a[:, None])
    x, y, z = [-1, 0, 0], [0, -1, 0], [0, 0, -1]
    if solid:
        q = G.quat_mul(G.quat_mul(turn(y, -angle), turn(x, -angle)), turn(z, -angle))
    else:
        q = G.quat_mul(turn(z, angle), G.quat_mul(turn(x, angle), turn(y, angle)))
    return G.quat_rows(q).reshape(n, 3, 3)


def stand(face, solid, size, angle, way, pos, camera):
    """Матрицы частиц (n×3×3): размер со знаками отражений, поворот и оси разом. У спрайта ширина — x, высота — y; у сетки высотой
    становится её ось z, и растягивается она вдоль неё."""
    x, y, z = np.asarray(size, float).T
    c, s, no, one = np.cos(angle), np.sin(angle), np.zeros(len(angle)), np.ones(len(angle))
    table = lambda *rows: np.stack([np.stack(r, 1) for r in rows], 1)
    if face == 'NoLock':
        return tumble(angle, solid) * np.stack([x, z, y] if solid else [x, y, z], 1)[:, :, None]
    if solid:
        return table((c, no, -s), (no, one, no), (s, no, c)) @ mesh_axes(face, way, pos, camera) * np.stack([x, z, y], 1)[:, :, None]
    right, down, look = card_axes(face, way, pos, camera)
    k = np.abs(y / np.where(np.abs(x) < 1e-9, 1e-9, x))       # растяжение ложится уже поверх поворота, вдоль осей плоскости
    k = np.where(k < 1e-9, 1.0, k)
    return table((c, s, no), (s, -c, no), (no, no, one)) @ np.stack([right, down * k[:, None], look], 1) * np.stack([x, y / k, z], 1)[:, :, None]


# ---------- полёт

class Flock:
    """Частицы одного испускателя: каждая летит от места рождения, растёт, крутится, тянется и гаснет. place(t) — место испускателя (кости —
    в мире), births — когда они рождаются, секунд от start. Случайное число у частицы одно: от него и разброс всех её величин, и
    отражения; у цвета их своих четыре."""

    def __init__(self, e, mesh, place, start, when, seed, size=1.0, slow=1.0, stop=None):
        """size — во сколько раз крупнее сам объект, slow — во сколько раз растянуты испускатель и, если он велит, жизнь его частиц."""
        n, rnd = len(when), np.random.default_rng(seed)
        num = lambda k, d=0.0: float(np.atleast_1d(e.get(k, d))[0])
        self.e, self.mesh, self.place, self.start, self.solid = e, mesh, place, start, bool(e['mesh_filename'])
        self.chance = rnd.random(n)
        lot = self.chance * 2 - 1
        self.off = {k: lot * num(k + '_variance') for k in ('velocity_along', 'velocity_up', 'up_acceleration', 'scale', 'stretch', 'rotation_speed')}
        self.born = start + np.asarray(when, float)
        long = max(num('emitter_duration'), 1e-6) * slow
        when = self.born - start
        part = when % long / long if e.get('is_infinite') else np.clip(when / long, 0, 1)      # доля круга испускателя
        self.life = num('particle_duration') * np.maximum(1 + (rnd.random(n) * 2 - 1) * num('particle_duration_variance'), 0.05)
        self.life = self.life * (slow if num('scale_particle_duration') else 1.0)
        self.stop, self.rush = stop, num('anim_speed_scale_on_death')
        self.grow = np.atleast_1d(over(e['emit_scale'], part)) * np.ones(n) * size
        self.pos, self.way, self.long = np.zeros((n, 3)), np.zeros((n, 3)), np.ones(n)
        wide, whole = np.atleast_1d(over(e.get('scatter_cone_size', 0.0), part)) * np.ones(n), num('scale_to_bone_length')
        for i, t in enumerate(self.born):
            bones = np.asarray(place(t).bones, float)
            self.pos[i], self.way[i] = birth(e['kind'], bones, rnd, wide[i], i, num('distribute_distance'))
            if whole > 0 and len(bones) > 1:                   # вытянута — и только вытянута — на длину своей кости
                self.long[i] = np.linalg.norm(bones[1] - bones[0]) / whole
        flip = np.where((np.stack([self.chance, self.chance * 2 % 1], 1) < 0.5) & [bool(num('random_flip_x')), bool(num('random_flip_y'))], -1.0, 1.0)
        deep = {'Mirror_Old': flip[:, 0], 'Rotate': flip[:, 0]}.get(e.get('flip_mode'), np.ones(n))
        self.flip = np.stack([flip[:, 0] * (flip[:, 1] if e.get('flip_mode') == 'Rotate' else 1.0), flip[:, 1], deep], 1)
        way = np.sign(num('rotation_direction'))
        self.sense = np.full(n, way) if way else np.where(np.arange(n) % 2, -1.0, 1.0)
        self.turn = rnd.random(n) * 2 * math.pi if e.get('rotation_lock_type') == 'Random' else np.zeros(n)
        self.grid = np.array([num('number_of_frames', 1) or 1, num('number_of_frames_y', 1) or 1])
        self.first = rnd.random(n) * 16
        x = np.linspace(0.0, 1.0, KNOTS + 1)
        summed = lambda k: np.concatenate([[0.0], np.cumsum((lambda y: (y[1:] + y[:-1]) / 2)(over(e.get(k, 0.0), x) * np.ones(KNOTS + 1))) / KNOTS])
        self.x, self.paths = x, {k: summed(name) for k, name in (('velocity_along', 'velocity_along'), ('velocity_up', 'velocity_up'), ('rotation_speed', 'rotation_speed'),
                                                                 ('up_acceleration', 'up_acceleration_graph'))}
        self.tint = np.atleast_2d(over(e['emit_colour'], part).T) if 'emit_colour' in e else 1.0
        self.shade = (rnd.random((n, 4)) * 2 - 1) * np.atleast_1d(e.get('colour_variance', 0.0))
        held = num('is_locked_to_bone') or num('is_locked_movement_to_bone') or e.get('lock_mode') == '1' * 9      # едет вместе со своим местом
        self.tied = np.array([np.asarray(place(t).bones, float)[0] for t in self.born]) if held else None

    def lies(self):
        """Лежат ли частицы плашмя у самого пола — тогда они под всеми остальными."""
        if self.e.get('face_type') in ('FaceCamera', 'ZLock') or np.abs(self.pos[:, 2]).max() > LIFT:
            return False
        snap = self.snap(float(self.born[0] + self.life[0] / 2), True)
        if snap is None:
            return False
        p = np.einsum('kc,ncx->nkx', np.asarray(self.mesh['pos'], float), snap['map'](None))
        return bool(np.abs(p[..., 2]).max() < 0.05 * np.abs(p[..., :2]).max())

    def snap(self, t, early=False):
        """Снимок для Swarm в мгновение t или None — в воздухе никого. early — и в те первые мгновения, когда игра их ещё не показала."""
        if t < self.start + BORN - 1e-9 and not early:
            return None
        age = t - self.born
        if self.rush > 0 and self.stop is not None and t > self.stop:      # испускатель выключен — рождённые доживают своё в rush раз быстрее
            age = np.where(self.born <= self.stop, age + (t - self.stop) * (self.rush - 1), age)
        on = np.flatnonzero((age >= 0) & (age < self.life))
        if not len(on):
            return None
        e, age, life = self.e, age[on], self.life[on]
        x = age / life
        went = lambda k: life * (np.interp(x, self.x, self.paths[k]) + self.off[k][on] * x)      # сколько набралось за жизнь
        now = lambda k: over(e.get(k, 0.0), x) + self.off[k][on]
        fall = went('up_acceleration')                         # скорость падения; путь у игры — половина её на возраст
        down = np.array([0.0, 0.0, 1.0])
        pos = self.pos[on] + self.way[on] * went('velocity_along')[:, None] - np.outer(went('velocity_up') + age * fall / 2, down)
        if self.tied is not None:
            pos = pos + np.asarray(self.place(t).bones, float)[0] - self.tied[on]
        wide = self.grow[on] * now('scale')
        high = wide * (over(e.get('stretch', 1.0), x) + self.off['stretch'][on]) * self.long[on]
        size = np.stack([wide, high, wide], 1) * self.flip[on]
        if e.get('flip_mode') not in ('Mirror_Old', 'Rotate'):
            size[:, 2] = np.abs(size[:, 2])
        angle = self.turn[on] + self.sense[on] * went('rotation_speed')
        speed = self.way[on] * now('velocity_along')[:, None] - np.outer(now('velocity_up') + fall, down)
        still = np.linalg.norm(speed, axis=1, keepdims=True) < 1e-7      # не движется — смотрит туда, куда родилась
        way = np.where(still, self.way[on], speed) if e.get('rotation_lock_type') == 'Velocity' else None
        face, off = e.get('face_type'), np.atleast_1d(e.get('particle_offset') or 0.0) * np.ones(2)
        colour = over(np.reshape(e['colour'], (-1, 4)), x).T if 'colour' in e else np.stack([np.ones_like(x)] * 3 + [over(e.get('opacity', 1.0), x) * np.ones_like(x)], 1)
        out = {'pos': pos, 'map': lambda camera: stand(face, self.solid, size, angle, way, pos, camera), 'shift': (off[0], 0.0, off[1]) if self.solid else (off[0], off[1], 0.0),
               'solid': self.solid, 'swept': self.solid and way is not None, 'facing': face == 'FaceCamera', 'chance': self.chance[on], 't': t, 'start': self.start, 'fade': 1.0,
               'colour': np.maximum(colour + self.shade[on], 0.0) * (self.tint[on] if np.ndim(self.tint) else self.tint)}
        if self.grid.prod() > 1:
            nx, ny = self.grid
            if e.get('anim_play_once'):
                k = np.minimum(np.floor(nx * ny * x), nx * ny - 1)
            else:                                              # листает с кадра наугад, столько в секунду
                k = np.trunc(self.first[on] + float(np.atleast_1d(e.get('anim_speed', 1.0))[0]) * (t - self.start))
            line = np.floor((k + 0.5) / nx)
            out['uv'] = (self.mesh['uv'][None] + np.stack([(k - line * nx) % nx, line % ny], 1)[:, None]) / self.grid
        return out
