# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Ткань в движении: плащи, юбки, полосы и цепи босса в петлях ударов (зовёт catalog/boss_clips.py, поле правила "cloth": 1);
инструмент сборки каталога (только машина автора).

Навесная вещь игры несёт свою физику: точки ткани, треугольники, закреплённые точки (хвост .smd, boss_model.physics_of) и её
свойства (строки ClientAnimationController в .ao). Без движения ткани полосы на рукавах и цепи стоят жёстко, как в позе
сборки: в развороте с наклоном торчат вверх доской.

Что значат свойства (сняты с чисел 1875 вещей чудовищ 1.0.1.2 и с уже принятых картинок):
  linear_allowed_contraction — на какую долю нить может сложиться, не сопротивляясь; длиннее себя она не бывает;
  enclosure_radius, enclosure_angle — как далеко точка уходит от места, куда её ставит анимация: запас в единицах игры и
      поворот вокруг крепления в радианах (чем дальше точка от крепления по ткани, тем больше ей можно). Пара «5 и 0» —
      дрожь в пяти единицах, «0,2» — лёгкое покачивание полы. Нет ни того, ни другого — предела нет;
  animation_force_factor, animation_velocity_factor — пружина к анимации: ускорение на единицу отхода и доля разницы
      скоростей в секунду (частая пара 100 и 10 — пружина с затуханием); animation_max_velocity — предел этой скорости;
  normal_viscosity_multiplier, tangent_viscosity_multiplier — сопротивление воздуха поперёк ткани и вдоль неё, доли AIR;
  bend_stiffness, bend_allowed_angle (закон 2) — на сколько радиан два соседних треугольника гнутся свободно, а дальше их
      распрямляет ускорение на единицу отхода, как у пружины к анимации: без него плащ Азинии складывался книжкой.
  bend_to_animation — пишет не игра, а правило связки (springs): сгиб распрямляется к форме, которую вещи даёт её анимация в этот миг, а не
      к позе сборки. Щупальца Яманры стоят над головой кольцом; к позе сборки они ломались проволокой.
Капсулы тела ткань не пропускают (enable_collisions = false — пропускают), пол тоже. По закону 2 (поле правила "cloth": 2)
пол не держит то, что под него уводит сама анимация: Азиния в «Обмене местами» уходит под пол вместе с юбкой.

Петля повторяется, поэтому ткань считается LAPS кругов подряд, босс при этом идёт дальше, и берётся последний круг; к его
концу подмешан предыдущий, и шва нет."""
import heapq
import math

import numpy as np

import boss_model

WEIGHT = 981.0                                  # тяжесть, единиц игры в секунду за секунду (единица — около сантиметра)
AIR = 50.0                                      # сопротивление воздуха при множителе 1, долей скорости в секунду. В файлах числа нет;
                                                # с ним цепи Тариэля (0,05) повисают через треть секунды после взмаха, как на записи боя
LAPS = 3
STEPS, ROUNDS = 10, 6                           # шагов на кадр петли и проходов по нитям на шаг
SEAM = 8                                        # столько последних кадров круга переходят в предыдущий круг
SKIN = 1.0                                      # ткань держится от капсулы тела на столько


def number(told, key, other):
    v = told.get(key)
    return other if v is None else float(v)


def angle(x, hinge):
    """Как согнута ткань на общей стороне a–b: угол между треугольниками abc и bad (радианы, 0 — ровно), их нормали, высоты вершин
    c и d над стороной и места этих высот на ней (0 — у a, 1 — у b). Сдвиг c или d по нормали на h·δ убавляет угол на δ."""
    a, b, c, d = (x[hinge[:, i]] for i in range(4))
    side = b - a
    long = np.maximum(np.linalg.norm(side, axis=1), 1e-6)[:, None]
    axis = side / long
    one, two = np.cross(axis, c - a), np.cross(-axis, d - b)
    high = np.stack([np.linalg.norm(one, axis=1), np.linalg.norm(two, axis=1)])
    one, two = one / np.maximum(high[0], 1e-6)[:, None], two / np.maximum(high[1], 1e-6)[:, None]
    foot = np.stack([((c - a) * axis).sum(1), ((d - a) * axis).sum(1)]) / long[:, 0]
    return np.arctan2((np.cross(one, two) * axis).sum(1), (one * two).sum(1)), (one, two), high, foot


def straighten(x, w, slack, to=None):
    """Куда распрямляется согнутая ткань: сдвиг каждой точки до угла позы сборки (to — вместо неё форма, которую даёт анимация), slack радиан — даром."""
    bent, face, high, foot = angle(x, w.hinge)
    off = (bent - (w.fold if to is None else angle(to, w.hinge)[0]) + math.pi) % (2 * math.pi) - math.pi
    off = np.sign(off) * np.maximum(np.abs(off) - slack, 0.0)
    out = np.zeros_like(x)
    for k in (0, 1):
        push = face[k] * (high[k] * off)[:, None]
        np.add.at(out, w.hinge[:, 2 + k], push)
        np.add.at(out, w.hinge[:, 0], -push * (1 - foot[k])[:, None])
        np.add.at(out, w.hinge[:, 1], -push * foot[k][:, None])
    return out


class Weave:
    """Нити вещи: стороны треугольников, пары точек через общую сторону (чтобы ткань не складывалась вдвое), и у каждой
    свободной точки — её крепление (ближайшее по нитям) и длина пути до него."""

    def __init__(self, cloth):
        rest, tri = cloth['pos'], cloth['tri']
        n = len(rest)
        self.sides = np.unique(np.sort(np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1), axis=0)
        self.size = np.linalg.norm(rest[self.sides[:, 0]] - rest[self.sides[:, 1]], axis=1)
        over, far, hinge = {}, set(), []
        for t in tri.tolist():
            for i in range(3):
                key = tuple(sorted((t[i], t[(i + 1) % 3])))
                if key in over:
                    far.add(tuple(sorted((over[key], t[(i + 2) % 3]))))
                    hinge.append(key + (over[key], t[(i + 2) % 3]))
                over[key] = t[(i + 2) % 3]
        self.hinge = np.array(hinge, dtype=int).reshape(-1, 4)     # общая сторона и две вершины напротив неё
        self.fold = angle(rest, self.hinge)[0]
        self.far = np.array(sorted(far), dtype=int).reshape(-1, 2)
        self.wide = np.linalg.norm(rest[self.far[:, 0]] - rest[self.far[:, 1]], axis=1)
        near = {}
        for (a, b), d in zip(self.sides.tolist(), self.size):
            near.setdefault(a, []).append((b, d))
            near.setdefault(b, []).append((a, d))
        self.path, self.root = np.full(n, np.inf), np.full(n, -1)
        todo = []
        for p in sorted(set(int(p) for p in cloth['pins'])):
            self.path[p], self.root[p] = 0.0, p
            todo.append((0.0, p))
        while todo:
            d, i = heapq.heappop(todo)
            if d > self.path[i]:
                continue
            for j, size in near.get(i, ()):
                if d + size < self.path[j] - 1e-9:
                    self.path[j], self.root[j] = d + size, self.root[i]
                    heapq.heappush(todo, (d + size, j))
        self.free = np.isfinite(self.path) & (self.path > 0)       # до чего нити от крепления не доходят, то стоит по анимации

        def among(count, ends):
            return np.maximum(np.bincount(ends.ravel(), minlength=count), 1).astype(float)
        self.shares = among(n, self.sides), among(n, self.far)


def between(rows, travel, at):
    """Место в дробном кадре at (может быть за концом круга): плавно через четыре соседних кадра; travel — сдвиг за круг."""
    n = len(rows)
    i = int(math.floor(at))
    u = at - i
    a, b, c, d = (rows[(i + k) % n] + travel * ((i + k) // n) for k in (-1, 0, 1, 2))
    return b + 0.5 * u * (c - a + u * (2 * a - 5 * b + 4 * c - d + u * (3 * (b - c) + d - a)))


def normals(x, tri):
    """Нормаль ткани в каждой точке."""
    a = np.cross(x[tri[:, 1]] - x[tri[:, 0]], x[tri[:, 2]] - x[tri[:, 0]])
    out = np.zeros_like(x)
    for k in range(3):
        np.add.at(out, tri[:, k], a)
    return out / np.maximum(np.linalg.norm(out, axis=1), 1e-9)[:, None]


def pull(x, ends, size, least, share, free, k):
    """Один проход по нитям: длиннее size не бывает, короче least — тоже; точки у креплений стоят."""
    a, b = ends[:, 0], ends[:, 1]
    d = x[b] - x[a]
    n = np.maximum(np.linalg.norm(d, axis=1), 1e-6)
    off = np.where(n > size, n - size, np.minimum(n - least, 0.0)) / n * k
    step = d * (off / np.maximum(free[a] + free[b], 1.0))[:, None]
    move = np.zeros_like(x)
    np.add.at(move, a, step)
    np.add.at(move, b, -step)
    return x + move * (free * 1.4 / share)[:, None]


def keep_out(x, free, balls):
    """Вытолкнуть точки из капсул тела: balls — (a, ra, b, rb) рядами."""
    for a, ra, b, rb in balls:
        ab = b - a
        s = np.clip(((x - a) @ ab) / max(float(ab @ ab), 1e-6), 0.0, 1.0)
        d = x - (a + s[:, None] * ab)
        n = np.maximum(np.linalg.norm(d, axis=1), 1e-6)
        x = x + d * (np.maximum(ra + s * (rb - ra) + SKIN - n, 0.0) / n * free)[:, None]
    return x


def enclose(x, goal, room):
    """Не дальше room от места, куда точку ставит анимация (room — по точкам)."""
    off = x - goal
    n = np.linalg.norm(off, axis=1)
    return goal + off * np.minimum(1.0, room / np.maximum(n, 1e-6))[:, None]


def sway(cloth, goals, travel, balls, told, fps, laps=LAPS, law=1):
    """Движение одной вещи. goals — (кадров, точек, 3): куда точки ставит анимация, в осях игры вместе с ходом босса; travel —
    сдвиг босса за круг; balls — для каждого кадра [(a, ra, b, rb)]; told — свойства из .ao; law — закон ткани (поле
    правила cloth): 2 — ткань держит изгиб, а под пол уходит вслед за анимацией. -> такой же массив: где точки ткани."""
    w = Weave(cloth)
    n, dt = len(goals), 1.0 / fps / STEPS
    if not w.free.any():
        return goals.copy()
    free = w.free.astype(float)
    tight = w.size * (1.0 - min(max(number(told, 'linear_allowed_contraction', 0.0), 0.0), 1.0))
    radius, cone = told.get('enclosure_radius'), told.get('enclosure_angle')
    shut = radius is not None or cone is not None
    room = float(radius or 0.0) + 2 * math.sin(min(max(float(cone or 0.0), 0.0), math.pi) / 2) * np.where(w.free, w.path, 0.0)
    force, follow = number(told, 'animation_force_factor', 0.0), number(told, 'animation_velocity_factor', 0.0)
    fast = number(told, 'animation_max_velocity', 1e9)
    across, along = (AIR * number(told, k + '_viscosity_multiplier', 0.05) for k in ('normal', 'tangent'))
    weight = np.array([0.0, 0.0, number(told, 'gravity', WEIGHT)])
    stiff = number(told, 'bend_stiffness', 0.0) if law > 1 and len(w.hinge) else 0.0
    slack = number(told, 'bend_allowed_angle', 0.0)
    solid = balls if number(told, 'enable_collisions', 1.0) else []
    if solid:
        first = np.array([[b[0] for b in row] for row in solid]).reshape(n, -1, 3)
        last = np.array([[b[2] for b in row] for row in solid]).reshape(n, -1, 3)
        thick = [(b[1], b[3]) for b in solid[0]]
    goal = between(goals, travel, 0.0)
    x, was = goal.copy(), goal - (between(goals, travel, 1.0 / STEPS) - goal)
    seen = np.zeros((laps, n) + x.shape)
    for step in range(laps * n * STEPS):
        if step % STEPS == 0:
            k = step // STEPS
            seen[k // n, k % n] = x - travel * (k // n)
        at = (step + 1) / STEPS
        then, goal = goal, between(goals, travel, at)
        v, lead = (x - was) / dt, (goal - then) / dt
        speed = np.linalg.norm(lead, axis=1)
        lead = lead * np.minimum(1.0, fast / np.maximum(speed, 1e-6))[:, None]
        if across or along:                                        # воздух: поперёк ткани сильнее, чем вдоль
            m = normals(x, cloth['tri'])
            out = (v * m).sum(1)[:, None] * m
            v = out * math.exp(-across * dt) + (v - out) * math.exp(-along * dt)
        v = v + (lead - v) * (1 - math.exp(-follow * dt))
        v = v + (weight + force * (goal - x)) * dt
        if stiff:
            v = v + straighten(x, w, slack, goal if told.get('bend_to_animation') else None) * (stiff * dt)
        x, was = np.where(w.free[:, None], x + v * dt, goal), x
        for _ in range(ROUNDS):
            x = pull(x, w.sides, w.size, tight, w.shares[0], free, 1.0)
            if len(w.far):
                x = pull(x, w.far, np.inf, w.wide * (1 - 0.5), w.shares[1], free, 0.2)
        far = x - x[w.root]                                        # нить от крепления не длиннее пути до него
        size = np.linalg.norm(far, axis=1)
        x = np.where((w.free & (size > w.path))[:, None], x[w.root] + far * (np.where(w.free, w.path, 0.0) / np.maximum(size, 1e-6))[:, None], x)
        if shut:
            x = enclose(x, goal, room)
        if solid:
            a, b = between(first, travel, at), between(last, travel, at)
            x = keep_out(x, free, [(a[i], ra, b[i], rb) for i, (ra, rb) in enumerate(thick)])
        floor = np.maximum(goal[:, 2], -SKIN) if law > 1 else -SKIN
        x[:, 2] = np.where(w.free, np.minimum(x[:, 2], floor), x[:, 2])       # пол — z игры 0, вверх — меньше нуля
    out = seen[-1]
    m = min(SEAM, n // 3)
    for i in range(m):
        k = (i + 1) / m
        k = k * k * (3 - 2 * k)
        out[n - m + i] = out[n - m + i] * (1 - k) + seen[-2][n - m + i] * k
    return out


def drape(rows, root, travel, fps):
    """Новые места вершин вещи по кадрам: rows — её записи (boss_model.Reader.cloths), по одной на кадр; root — ход босса по
    кадрам в осях игры, travel — за круг."""
    r = rows[0]
    cloth, sk, told = r['cloth'], r['sk'], r['told']

    def seat(r):
        x = boss_model.skin(cloth['pos'], cloth['bones'], cloth['weights'], r['bind'], r['pose'])
        return boss_model.transform(x, r['up']) if r['up'] is not None else x
    goals = np.array([seat(r) + s for r, s in zip(rows, root)])
    balls = [[(a + s, ra, b + s, rb) for a, ra, b, rb in r['balls']] for r, s in zip(rows, root)]
    x = sway(cloth, goals, np.asarray(travel, float), balls if rows[0]['balls'] else [], told, fps, law=r.get('law', 1))
    out = []
    for r, at, s in zip(rows, x, root):
        up = r['up'] if r['up'] is not None else np.eye(4)
        W = boss_model.cling(sk, cloth, r['bind'], r['pose'], boss_model.transform(at - s, np.linalg.inv(up)))
        m = r['mesh']
        out.append(boss_model.transform(boss_model.skin(m['pos'], m['bones'], m['weights'], r['bind'], W), up))
    return out


def same(rows):
    """Одни и те же ли вещи в каждом кадре петли."""
    keys = [[r['key'] for r in row] for row in rows]
    return bool(keys) and bool(keys[0]) and all(k == keys[0] for k in keys)
