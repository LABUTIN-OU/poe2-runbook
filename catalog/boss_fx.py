# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Эффекты ударов поверх готовых кадров петли: камни, снаряды, брызги и пыль — по файлам игры.

Кадры тела остаются как есть; частицы считают effect_sim.py и effect_draw.py по графам самой игры, здесь — сцена (тело,
пол, камера), какие испускатели когда и где работают, и запись кадров с эффектами."""
import ast
import fnmatch
import functools
import json
import math
import multiprocessing
import os
import pickle
import re
import shutil
import struct
import time
from pathlib import Path

import numpy as np

import boss_model
import effect_draw as D
import effect_graph as G
import effect_light as L
import effect_old as O
import effect_sim as X
from effect_draw import FLIP
from effect_old import BORN, LIFT, over

SCALE = 2                                       # эффекты рисуются в кадре вдвое крупнее и сводятся к нему


GLOW = {1: (0.3, 0.10, 1.5), 2: (0.3, 0.10, 1.5),      # сияние: порог яркости, сила, во сколько раз весомее каждый следующий размах
        3: (0.3, 0.06, 0.8)}                    # у recipe 3 — по записи «Циклона» Тариэля: свет рядом с 20 тысячами точек молний и вокруг серпа
WIDTH = {1: 0.9, 2: 6.0, 3: 4.5}                # половина первого его размаха, точек экрана игры шириной 2560: у recipe 2 — по записям боя, σ 9, 18, 36, 72 и 144 точки в 1080p.
                                                # Размахи у игры в точках экрана, поэтому на 4K он вдвое у́же; у recipe 3 — такой: по записи боя с Тариэлем
                                                # (окно игры 2560 × 1440, первый размах — 8 её точек, 6,3 единицы у босса)
WAVE = {1: {}, 2: {}, 3: {'long': 0.75, 'step': 1.0}}      # размытие готовой картинки (D.bend): длиннее long на записи боя с Тариэлем нет — это видно
                                                # по шагу копий у серпа; step — единиц игры между копиями


@functools.lru_cache(4)
def _halo(side, half, recipe=1):
    """Размытие сияния: пять размахов, каждый вдвое шире прежнего (первый — две ширины WIDTH)."""
    unit = D.WIDE[0] / 2560.0 * side / (2 * half)               # точек кадра в точке экрана игры
    f, g = np.fft.rfftfreq(2 * side), np.fft.fftfreq(2 * side)
    r = 2 * (math.pi * unit) ** 2 * (g[:, None] ** 2 + f[None] ** 2)
    w = GLOW[recipe][2] ** np.arange(1, 6)
    return sum(k * np.exp(-r * (WIDTH[recipe] * 2 ** (i + 1)) ** 2) for i, k in enumerate(w / w.sum()))[..., None]


def glare(c, calm, half, recipe=1):
    """Сияние вокруг яркого, как в игре: чем ярче точка, тем сильнее (квадратично). c — размера calm или крупнее в целое число раз. calm — кадр без эффектов: сам он не светится,
    и точки, до которых сияние не доходит, остаются прежними; half — полуширина кадра в единицах игры."""
    limit, force, _ = GLOW[recipe]
    over = lambda x: x * np.maximum(x.mean(2, keepdims=True) - limit, 0.0)
    n, k, b = len(calm), len(c) // len(calm), over(np.minimum(c, D.HOT))
    b = np.maximum((b if k == 1 else b.reshape(n, k, n, k, 3).mean((1, 3))) - over(calm), 0.0)
    if b.max(initial=0.0) < 1e-3:
        return np.zeros_like(b)
    b = np.fft.rfft2(np.pad(b, ((0, n), (0, n), (0, 0))), axes=(0, 1)) * _halo(n, round(half, 1), recipe)
    return force * np.maximum(np.fft.irfft2(b, s=(2 * n, 2 * n), axes=(0, 1))[:n, :n], 0.0)


class Scene:
    """Готовые кадры петли: картинка, тело (сетка по кадрам), камера, фон."""

    recipe = 1                                                  # каким рисованием снимается связка (recipe_of)

    def __init__(self, folder, camera, background, light, side=480):
        self.folder = Path(folder)
        z = np.load(self.folder / 'anim.npz')
        self.frames, self.faces = z['frames'], z['faces']
        self.root, self.cut, self.fps = z['root'].astype(float), bool(z['cut']) if 'cut' in z.files else False, float(z['fps'])
        self.look, self.dist = camera['look'], float(camera['dist'])
        self.background, self.light, self.side, self.big = background, light, side, side * SCALE
        self.count = len(self.frames)

    def camera(self, i, back=False, at=None, lamps=()):
        """Камера кадра. back — для того, что осталось с прошлого круга: он прошёл сзади на весь путь петли; at — место (оси
        игры) эффекта, посчитанного в начале координат: камера сдвинута на столько же обратно."""
        root = self.root[i]
        if back:
            root = root + self.root[-1] + (self.root[-1] - self.root[-2] if len(self.root) > 1 and not self.cut else 0) - self.root[0]
        if at is not None:
            root = root - np.asarray(at, float) * FLIP
        cam = D.Camera(self.look, self.dist, root)
        cam.lamps = [(p + (root - self.root[i]) * FLIP, rgb, radius) for p, rgb, radius in lamps]
        return cam

    def picture(self, i):
        """Кадр на фоне рамки — как его сводит кодировщик: float 0…255, side × side × 3; и непрозрачность."""
        from PIL import Image
        fr = np.asarray(Image.open(self.folder / 'frames' / ('f%04d.png' % i)).convert('RGBA'), float)
        a = fr[..., 3:] / 255.0
        return np.round(fr[..., :3] * a + self.background * (1 - a)), a[..., 0]

    def frame(self, i, textures, lamps=(), soil=(0.15, 0.15, 0.15)):
        """Кадр i крупно, с глубиной тела и пола; lamps — точечный свет этого мгновения, soil — цвет земли под ним."""
        img, _a = self.picture(i)
        cam = self.camera(i, lamps=lamps)
        big = np.repeat(np.repeat(img, SCALE, 0), SCALE, 1).reshape(-1, 3)
        depth = cam.floor_depth(self.big).ravel()
        pos = self.frames[i].astype(float) * FLIP
        scr = cam.screen(pos, self.big)
        colour = plain = D.to_linear(big / 255.0)
        if lamps:
            body, normal = D.surface(scr, self.faces, self.big, pos)
            colour = self.lit(colour, depth, body, normal, cam, soil)
        else:
            body = D.depth_map(scr, self.faces, self.big)
        out = D.Frame(colour, np.minimum(depth, body), cam, self.big, self.light, textures, (pos, self.faces))
        out.lamp = colour - plain if lamps else None
        return out, img

    def lit(self, colour, floor, body, normal, cam, soil):
        """Точечный свет на готовом кадре. Цвет самого тела — из картинки: она делится на свет съёмки в этой точке; пол — земля
        места, где стоит босс, и только внутри пятна света."""
        out = colour.copy()
        z = np.minimum(floor, body)
        for on, up in ((body < floor, False), (floor <= body, True)):
            pix = np.flatnonzero(on & (z < D.BIG / 2))
            p = cam.points(pix, z[pix], self.big)
            if up:
                n = np.tile(np.array([[0.0, 0.0, -1.0]], np.float32), (len(pix), 1))
                own = np.asarray(soil, np.float32) * cam.lying(pix, z[pix], self.big)[:, None]
            else:
                n = normal[pix]
                n = np.where(((np.asarray(cam.pos) - p) * n).sum(1)[:, None] < 0, -n, n)
                shot = np.maximum(n @ np.asarray(cam.sun, np.float32), 0.0)[:, None] * np.float32(D.SUN) + D.SKY.astype(np.float32)
                own = np.minimum(colour[pix] / (shot * self.light), 0.8)
            out[pix] += own * L.shine(cam.lamps, p, n)
        return out

    def save(self, frame, img, path):
        """Свести крупный кадр к размеру петли; точки, которых эффекты не коснулись, — ровно прежние."""
        from PIL import Image
        s, k = self.side, SCALE
        less = lambda c, k=k: c.reshape(s, k, s, k, 3).mean((1, 3))
        move, calm, half = frame.move(), D.to_linear(img / 255.0), D.HALF * self.dist
        c, light = less(np.minimum(frame.colour, 1.0)), (frame.colour + frame.extra).reshape(s * k, s * k, 3)      # ярче белого точка на экране не бывает — и при сведении весит не больше
        if move is not None:                                   # волна удара размазывает готовую картинку; сияние — уже поверх
            n, m = k * frame.fine, frame.fine                  # сдвиг меняется от точки к точке: каждая берёт своё место, сводится уже цвет
            big, move = lambda x: np.repeat(np.repeat(x.reshape(s * k, s * k, 3), m, 0), m, 1), move.reshape(s * n, s * n, 4)
            whole = big(frame.colour)
            c = D.bend(np.minimum(whole, 1.0), move, frame.camera, whole, **WAVE[self.recipe])
            if self.recipe > 1:                                # светится то, что вышло после волны
                c, light = np.minimum(c, 1.0), D.bend(big(light), move, frame.camera, **WAVE[self.recipe])
            c = less(c, n)
        c = c + glare(less(light) if self.recipe == 1 else light, calm, half, self.recipe)
        out = np.round(D.to_srgb(c) * 255.0)
        Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).save(path)


class Kit:
    """Всё, что нужно испускателям: материалы, сетки, текстуры из файлов игры."""

    def __init__(self, files, log=print, decoded=None):
        self.files, self.log = files, log
        self.lib = G.Library(files)
        self.textures = D.Textures(files.dds, log, decoded)
        self.meshes, self.pets, self.olds, self.things, self.trails, self.skins = {}, {}, {}, {}, {}, {}
        import boss_clips as bc
        self.reader = bc.Reader(files)
        self.reader.old_clips = True

    def mesh(self, path):
        if path and path not in self.meshes:
            self.meshes[path] = D.mesh_of(self.files.get(path), path)
        return self.meshes[path] if path else None

    def pet(self, path):
        """Испускатели файла .pet; прежнего формата (без JSON) — old_pet."""
        if path not in self.pets:
            t = self.files.text(path)
            at = t.rfind('{', 0, t.find('"gpu_emitters"')) if '"gpu_emitters"' in t else len(t)      # в одном файле бывают и прежние, и новые
            self.pets[path] = (json.JSONDecoder().raw_decode(t[at:])[0].get('gpu_emitters') or []) if at < len(t) else []
            self.olds[path] = old_pet(t[:at])
        return self.pets[path]

    def old(self, path):
        self.pet(path)
        return self.olds[path]

    def trail(self, path):
        if path not in self.trails:
            self.trails[path] = D.trail_layers(self.files.text(path))
        return self.trails[path]

    def emitters(self, path, place, start, seed, end=None, only=None, whole=None):
        """Испускатели файла .pet с их проходами рисования. whole — сколько длится событие, если его конец назван."""
        out = []
        for i, em in enumerate(self.pet(path)):
            passes = [p for p in em.get('render_passes') or [] if p.get('render_material')]      # проход без материала ничего не рисует
            if not passes or (only is not None and i not in only):
                continue
            mesh = em.get('particle_mesh')
            cut = self.mesh(mesh) if em.get('vertex_groups') else None
            e = X.Emitter(self.lib, em, place, start, (seed, i), end, cut and cut['groups'], self.textures.get, whole)
            e.passes = [D.Pass(self.lib, em, p, self.mesh(p.get('particle_mesh') if p.get('overwrite_mesh') else mesh)) for p in passes]      # у прохода бывает своя сетка
            e.name = '%s #%d %s' % (path.rsplit('/', 1)[-1], i, em['update_material'].rsplit('/', 1)[-1])
            out.append(e)
        return out

    def skin(self, path):
        """Части сетки объекта (.sm): [(сетка, материал)]; у многих объектов она пустая."""
        if path not in self.skins:
            smd, mats, _box = self.reader.sm_info(path)
            self.skins[path] = D.skins_of(self.files.get(smd), mats, smd) if mats else []
        return self.skins[path]

    def thing(self, path):
        if path not in self.things:
            self.things[path] = Thing(self, path)
        return self.things[path]

    def own(self, mat):
        """Картинки материала тела — проходу поверх тела, который берёт их себе (узлы SampleAlbedoTexture и SampleNormalTexture)."""
        j = self.reader._mat(mat) or {}
        return {'colour': self.reader.colour_texture(mat), 'normal': self.reader._param_texture(j, r'normal'), 'cut': self.reader.material_kind(mat) == 'cutout'}

    def dress(self, path):
        """Сетки объекта, какими игра его показывает: без спрятанных частей и с его материалами — [(сетка, материал)]."""
        info, out = self.reader.ao_info(path), []
        for sm in info['skins']:
            hidden = info['hide'].get(sm.lower(), set()) | info['hide'].get(None, set())
            for mesh, mat in self.skin(sm):
                if mesh['name'] not in hidden:
                    mesh = dict(mesh, raw=mesh['pos'], place=np.unique(np.round(mesh['pos'], 3), axis=0, return_inverse=True)[1].reshape(-1))
                    out.append((mesh, info['shape_mats'].get(mesh['name'], mat)))
        return out


# ---------- частицы прежнего формата (.pet без JSON)

def old_pet(text):
    """Испускатели: вид (kind), материал, сетка, числа и ряды по семи точкам жизни частицы (или испускателя)."""
    version = re.match(r'\s*version (\d+)', text)
    if version:
        return O.read(text, int(version.group(1)))
    out = []
    for block in re.findall(r'^\{\s*$(.*?)^\}', text, re.S | re.M):
        e = {'mesh_filename': '', 'kind': 'PointEmitter'}
        for line in block.splitlines():
            w = line.split()
            if len(w) == 1 and w[0].startswith('"'):
                e['material'] = w[0].strip('"')
            elif len(w) == 1 and w[0].endswith('Emitter'):
                e['kind'] = w[0]
            elif len(w) > 1:
                try:
                    v = [[int(x.zfill(8)[i:i + 2], 16) / 255.0 for i in (2, 4, 6, 0)] for x in w[1:]] if w[0] == 'colour' else [float(x) for x in w[1:]]
                except ValueError:
                    v = [' '.join(w[1:]).strip('"')]
                e[w[0]] = v if len(v) > 1 else v[0]
        if e.get('material'):
            out.append(e)
    return out


# ---------- объекты эффектов (.ao)

def sockets_of(text):
    """Точки крепления объекта: {имя: (кость, сдвиг в её осях)}."""
    out = {}
    for m in re.finditer(r'socket\s*=\s*"([^"]+)"((?:\s*(?:parent|translation|rotation)\s*=\s*"[^"]*")*)', text):
        own = dict(re.findall(r'(\w+)\s*=\s*"([^"]*)"', m.group(2)))
        out[m.group(1)] = (own.get('parent') or 'root', [float(x) for x in (own.get('translation') or '0 0 0').split()])
    return out


class Thing:
    """Объект эффекта: что включает каждая его анимация и где стоят его кости (в своих осях)."""

    def __init__(self, kit, path):
        import boss_clips as bc
        self.kit, self.path = kit, path
        self.clips, self.groups, self.default, self.skeleton, self.sockets, self.skins = {}, {}, None, None, {}, []
        self.every, self.views, self.after, self.size, self.lift, self.lamps, self.dark = {}, {}, {}, 1.0, 0.0, [], False
        self.sets = {}                                 # группы анимаций: {группа: [(анимация, вес)]}
        for text in bc.ao_chain(kit.files, path):
            flat = re.sub(r"'\[.*?\]'", "''", text, flags=re.S)
            for clip, evs in bc.ao_events(text).items():
                self.clips.setdefault(clip, []).extend(e for e in evs if e.get('type') in SHOWN)
                self.every.setdefault(clip, []).extend(evs)
            self.views.update(bc.ao_views(text))
            self.after.update(re.findall(r'\bon_end_(\w+)\s*=\s*\{\s*PlayAnimation\(\s*(\w+)\s*\)', flat))
            for name, rows in re.findall(r'^\s*group\s*=\s*"([^"]+)"((?:\s*group_entry\s*=\s*"[^"]+")+)', flat, re.M):
                self.sets[name] = [(c, float(part)) for c, part in re.findall(r'"(\S+)\s+([\d.]+)"', rows)]
            for body in re.findall(r'\bAnimatedRender\s*\{([^{}]*)\}', flat):
                for name, value in re.findall(r'^\s*(scale|z_translation)\s*=\s*([-\d.]+)', body, re.M):
                    if name == 'scale':
                        self.size = float(value)
                    else:
                        self.lift = float(value)
            self.lamps += L.lights_in(flat)
            self.dark = self.dark or bool(re.search(r'\bdisable_mesh_lights\s*=\s*true', flat))
            self.groups.update(bc.bone_groups(text))
            m = re.search(r'default_animation\s*=\s*"([^"]+)"', flat)
            self.default = m.group(1) if m else self.default
            m = re.search(r'skeleton\s*=\s*"([^"]+)"', flat)
            self.skeleton = m.group(1) if m else self.skeleton
            self.skins += re.findall(r'skin\s*=\s*"([^"]+)"', flat)
            self.sockets.update(sockets_of(flat))
        self.poses, self.live, self.burns, self.far = {}, {}, None, None
        self.bones, self.light = {}, L.light_of(kit.files.get(self.skeleton)) if self.skeleton else None
        if self.skeleton:
            sk = kit.reader.plain(self.skeleton)
            W = boss_model.world(sk)
            self.bones = {b['name']: W[i] for i, b in enumerate(sk['bones'])}
        self._hang(self.bones)

    def _hang(self, bones):
        """Точки крепления — к костям."""
        for name, (parent, shift) in self.sockets.items():
            W = bones.get(parent, np.eye(4)).copy()
            W[3, :3] = np.asarray(shift) @ W[:3, :3] + W[3, :3]
            bones[name] = W

    def points(self, group):
        """Точки костей группы; без группы — сам объект."""
        out = [self.bones[b][3, :3] for b in self.groups.get(group) or [] if b in self.bones]
        return np.array(out) if out else np.zeros((1, 3))

    def events(self, clip=None):
        """[(файл .pet или .trl, группа костей, с, по | None)] анимации clip."""
        return [(e['filename'], e.get('bone_group'), float(e.get('time') or 0.0), float(e['end_time']) if 'end_time' in e else None)
                for e in self.clips.get(clip or self.default) or []]

    def length(self, clip=None):
        """Сколько секунд идёт анимация."""
        own = self._clip(clip)
        return own[2] / own[1] if own else 0.0

    def effects(self, clip=None):
        """[(файл .pet или .trl, точки костей, с, по | None)] анимации clip (без имени — та, что играет сама)."""
        out = []
        for e in self.clips.get(clip or self.default) or []:
            out.append((e['filename'], self.points(e.get('bone_group')), float(e.get('time') or 0.0), float(e['end_time']) if 'end_time' in e else None))
        return out

    # ----- объект, чьи кости движутся (след клинка, волна, бегущая по земле)

    def _clip(self, clip):
        """(скелет с дорожками анимации, её кадров в секунду, кадров) или None — такой анимации нет."""
        name = clip or self.default
        if not self.skeleton or name not in [a['name'] for a in self.kit.reader.plain(self.skeleton)['anims'] or []]:
            return None
        sk = self.kit.reader.plain(self.skeleton, name)
        return sk, float(sk['anim']['fps'] or 30), max((float(k[-1, 0]) for tr in sk['tracks'].values() for k in tr if k is not None and len(k)), default=0.0)

    @property
    def long(self):
        """Насколько луч протянут в файле: он лежит вдоль −y, до дальней из своих костей и точек сетки."""
        if self.far is None:
            self.far = max([0.0] + [-float(W[3, 1]) for W in self.bones.values()] + [-float(mesh['pos'][:, 1].min()) for mesh, _mat in self.kit.dress(self.path)])
        return self.far

    def _pulled(self, pose, reach):
        """Поза луча, чья цель в reach единицах: игра растягивает его целиком — вместе с костями и сеткой, — пока он не достанет до неё."""
        grow = np.diag([1.0, reach / self.long, 1.0, 1.0])
        return {n: W @ grow for n, W in pose.items()}

    def at(self, clip, group, t, reach=None):
        """Точки костей группы через t секунд после начала анимации clip."""
        import boss_clips as bc
        sk, fps, last = self._clip(clip)
        key = clip or self.default, round(min(max(t, 0.0) * fps, last), 3)
        if key not in self.poses:
            with bc.smooth_keys():
                W = boss_model.world(sk, key[1])
            self.poses[key] = {b['name']: W[i] for i, b in enumerate(sk['bones'])}
            self._hang(self.poses[key])
        pose = self.poses[key] if reach is None else self._pulled(self.poses[key], reach)
        out = [pose[b][3, :3] for b in self.groups.get(group) or [] if b in pose]
        return np.array(out) if out else np.zeros((1, 3))

    def moves(self, clip=None):
        """Движутся ли в анимации кости, на которых что-то включается."""
        name = clip or self.default
        if name not in self.live:
            groups, own = {e.get('bone_group') for e in self.clips.get(name) or []}, self._clip(clip)
            times = np.linspace(0.0, own[2] / own[1], 9) if own else []
            self.live[name] = any(np.abs(self.at(clip, g, t) - self.at(clip, g, 0.0)).max() > STILL for g in groups for t in times[1:])
        return self.live[name]


    # ----- объект на часах игры: отрезки анимаций, что сменяют друг друга (Show.play)

    def pick(self, clip, seed):
        """Какую анимацию объект играет на самом деле: названную, а если такой у него нет — свою default_animation; вместо группы — одну
        из её анимаций наугад, по весам. seed() — откуда случай: берут его, только когда есть из чего выбирать."""
        known = clip and (clip in self.sets or clip in self.clips or clip in self.views or self._clip(clip))
        name = clip if known else self.default
        if name not in self.sets:
            return name
        clips, parts = zip(*self.sets[name])
        return str(np.random.default_rng(seed()).choice(clips, p=np.array(parts) / sum(parts)))

    def track(self, clip):
        """(анимация скелета, с какой её секунды, сколько секунд) у анимации или отрезка (view_of) clip."""
        base, begin, finish, _without = self.views.get(clip, (clip, 0.0, None, ()))
        whole = self.length(base)
        if finish is not None and any(float(e.get('time') or 0.0) > whole + 1e-6 for e in self.every.get(clip) or []):
            whole = max(whole, finish / 1000.0)      # отрезок длиннее своей анимации: кости стоят, а события идут до названного конца
        begin, finish = begin / 1000.0, whole if finish is None else min(finish / 1000.0, whole)
        return base, begin, max(finish - begin, 0.0)

    def spans(self, clips=None, until=None, end=None):
        """Что и когда объект играет на своих часах: [(отрезок, с, по)]. Сам он идёт от default_animation по on_end_…, clips — то же по правилу;
        последний отрезок повторяется до until, за ним — end."""
        names = list(clips or [self.default])
        while not clips and self.after.get(names[-1]) and self.after[names[-1]] not in names:
            names.append(self.after[names[-1]])
        out, t = [], 0.0
        for i, name in enumerate(names):
            t1 = until if until is not None and i == len(names) - 1 else t + self.track(name)[2]
            t1 = t1 if until is None else min(t1, until)
            if t1 > t + 1e-6:
                out.append((name, t, t1))
            t = max(t, t1)
        if end:
            out.append((end, t, t + self.track(end)[2]))
        if not out:
            raise ValueError('объект %s: в анимациях %s ни одного кадра' % (self.path, ', '.join(map(str, names))))
        return out

    def happens(self, clip, kinds):
        """События отрезка: свои и те, что попали в него из общей анимации, — [(с, по | None, событие)] от начала отрезка."""
        base, begin, long = self.track(clip)
        row = lambda e, zero: (float(e.get('time') or 0.0) - zero, float(e['end_time']) - zero if 'end_time' in e else None, e)
        out = [row(e, 0.0) for e in self.every.get(clip) or [] if e.get('type') in kinds]
        if clip in self.views:
            out += [r for r in (row(e, begin) for e in self.every.get(base) or [] if e.get('type') in kinds and e['type'] not in self.views[clip][3]) if -1e-6 <= r[0] < long]
        return sorted(out, key=lambda r: r[0])

    def shows(self, spans, kinds=None):
        """То же на часах объекта: [(событие, с, по, назван ли конец)]. В отрезке, который повторяется, событие из самого его начала без конца — одно на
        всё это время (частицы сами идут по кругу), остальные срабатывают каждый круг. Конец отрезка — конец всего, что он включил."""
        out = []
        for clip, s0, s1 in spans:
            long = self.track(clip)[2]
            rounds = max(math.ceil((s1 - s0) / long - 1e-6), 1) if long > 1e-6 else 1
            for x0, x1, e in self.happens(clip, kinds or SHOWN):
                for k in range(1 if x1 is None and x0 < 0.05 else rounds):
                    t0 = s0 + k * long + x0
                    if t0 < s1 - 1e-6:
                        out.append((e, t0, s1 if x1 is None else min(t0 + x1 - x0, s1), x1 is not None))
        return out

    def round(self, t, spans):
        """Сколько длится круг отрезка, если событие в миг t часов объекта — из самого его начала: такое shows даёт одно на все круги."""
        clip, s0, _s1 = next((s for s in spans if t < s[2] - 1e-9), spans[-1])
        return self.track(clip)[2] if t - s0 < 0.05 else None

    def moment(self, name, spans):
        """Когда на часах объекта срабатывает его событие name (contact — удар) или начинается его анимация name."""
        for e, t0, _t1, _named in self.shows(spans, ('StandardEventType',)):
            if e.get('name') == name:
                return t0
        for clip, s0, _s1 in spans:
            if clip == name:
                return s0
        raise KeyError('у объекта %s нет события %s' % (self.path, name))

    def _spot(self, t, spans):
        """(анимация скелета, её секунда) в миг t часов объекта."""
        clip, s0, s1 = next((s for s in spans if t < s[2] - 1e-9), spans[-1])
        base, begin, long = self.track(clip)
        x = min(max(t, s0), s1) - s0
        return base, begin + (x % long if x > long + 1e-6 > 1e-6 else x)

    def where(self, group, t, spans, reach=None):
        """Точки костей группы (в осях объекта) в миг t его часов; reach — сколько единиц лучу до цели (Show.ray)."""
        base, x = self._spot(t, spans)
        return self.at(base, group, x, reach) if self._clip(base) else self.points(group)

    def posed(self, mesh, t, spans, reach=None):
        """Точки его сетки (в осях объекта) в миг t его часов; reach — как в where."""
        base, x = self._spot(t, spans)
        if not self._clip(base):
            return mesh['pos']
        self.at(base, None, x)
        sk, fps, last = self._clip(base)
        pose = self.poses[base, round(min(max(x, 0.0) * fps, last), 3)]
        pose = pose if reach is None else self._pulled(pose, reach)
        names = [b['name'] for b in sk['bones']]
        return boss_model.skin(mesh['pos'], mesh['bones'], mesh['weights'], [self.bones[n] for n in names], [pose[n] for n in names])

    def tint(self, mesh, t, spans):
        """Что кости в миг t его часов делают с рисунком сетки: {uv — развёртка со сдвигом, colour — цвет точек, в нём их непрозрачность};
        {} — ничего. Кость без такой дорожки не сдвигает и не гасит, точка сетки берёт среднее своих костей по весам."""
        base, x = self._spot(t, spans)
        own = self._clip(base)
        if not own or not own[0].get('tints'):
            return {}
        sk, fps, _last = own
        bones = np.tile([0.0, 0.0, 1.0], (len(sk['bones']), 1))
        for b, keys in sk['tints'].items():
            bones[b] = [np.interp(x * fps, keys[:, 0], keys[:, k]) for k in (1, 2, 3)]
        parts = mesh['weights'] / np.maximum(mesh['weights'].sum(1, keepdims=True), 1e-9)
        out = (bones[mesh['bones']] * parts[..., None]).sum(1)
        if np.allclose(out, [0.0, 0.0, 1.0], atol=1e-6):
            return {}
        return {'uv': mesh['uv'] + out[:, :2], 'colour': np.concatenate([np.ones((len(out), 3)), out[:, 2:]], 1)}

    def fires(self):
        """Свет внутри его анимаций: {анимация: [источник]}; игра гасит его у объекта со своим светом (disable_mesh_lights)."""
        if self.burns is None:
            files = self.kit.files
            self.burns = L.lights_of(files.get(self.skeleton), files.oodle.unbundle) if self.skeleton and not self.dark else {}
        return self.burns


SHOWN = 'ParticleEffectEventType', 'TrailsEffectEventType'      # события, от которых что-то видно
STILL = 0.5                                     # кости объекта, что сдвинулись меньше, стоят


# ---------- движение

def turn_to(way):
    """Поворот, который ставит «вперёд» модели (−y) вдоль way."""
    a, b = np.array([0.0, -1.0, 0.0]), np.asarray(way, float) / max(np.linalg.norm(way), 1e-9)
    d = float(a @ b)
    if d < -0.99999:
        return np.array([0.0, 0.0, 1.0, 0.0])
    q = np.append(np.cross(a, b), 1.0 + d)
    return q / np.linalg.norm(q)


def stand(turn=0.0, tilt=0.0):
    """Поворот объекта на полу: turn — на сколько градусов его «вперёд» (−y) отвёрнуто к +x, tilt — на сколько его верх отклонён назад:
    то, что в файле падает отвесно, падает тогда наискось и вперёд."""
    a, b = math.radians(turn) / 2, math.radians(tilt) / 2
    return tuple(G.quat_mul(np.array([[0.0, 0.0, math.sin(a), math.cos(a)]]), np.array([[math.sin(b), 0.0, 0.0, math.cos(b)]]))[0])


class Flight:
    """Полёт снаряда по дуге из p0 в p1 за T секунд, с мгновения t0 (оси игры, z вниз)."""

    def __init__(self, p0, p1, t0, T, gravity):
        self.p0, self.p1, self.t0, self.T, self.g = np.asarray(p0, float), np.asarray(p1, float), t0, T, np.array([0.0, 0.0, gravity])
        self.v0 = (self.p1 - self.p0) / T - 0.5 * self.g * T
        self.t1 = t0 + T

    def at(self, t):
        x = min(max(t - self.t0, 0.0), self.T)
        return self.p0 + self.v0 * x + 0.5 * self.g * x * x

    def way(self, t):
        return self.v0 + self.g * min(max(t - self.t0, 0.0), self.T)

    def place(self, bones):
        return lambda t: X.Place(self.at(t), turn_to(self.way(t)), bones=bones)


class Sweep:
    """Кости, которые оставляют след с t0 по t1: места — узлами по 1/240 с, между ними — прямо. bones(t) — k×3 в мире;
    с root(t) след едет вместе с ним (слой locked_to_parent: оставленное держится за босса, а не за пол)."""

    def __init__(self, bones, t0, t1, root=None):
        self.bones, self.t0, self.t1, self.known, self.root = bones, t0, t1, {}, root

    def _node(self, i):
        if i not in self.known:
            t = min(self.t0 + i / 240.0, self.t1)
            self.known[i] = np.asarray(self.bones(t), float) - (0.0 if self.root is None else self.root(t))
        return self.known[i]

    def at(self, t):
        x = (min(max(t, self.t0), self.t1) - self.t0) * 240.0
        i = int(x)
        return self._node(i) + (self._node(i + 1) - self._node(i)) * (x - i) if x > i else self._node(i)

    def seen(self, now):
        """Где в миг now лежит то, что кости оставили: функция времени, когда оставили."""
        return self.at if self.root is None else lambda t: self.at(t) + self.root(now)


# ---------- частицы прежнего формата, которые летят

def flies(e):
    """Летят ли частицы испускателя прежнего формата, крутятся или тянутся: на месте лишь растут и гаснут отпечатки на полу."""
    far = max((np.abs(np.atleast_1d(e[k])).max() for k in ('velocity_along', 'velocity_up', 'up_acceleration_graph') if k in e), default=0.0) * float(e['particle_duration'])
    return far > 1.0 or np.abs(np.atleast_1d(e.get('rotation_speed', 0.0))).max() > 0 or np.abs(np.atleast_1d(e.get('stretch', 1.0)) - 1.0).max() > 1e-6


def flow_of(e, length):
    """Когда рождаются летящие частицы: как births_of, но бесконечный испускатель повторяет свой ряд, пока длится объект (length, с), а короткая
    вспышка даёт хоть одну частицу — иначе слой в файле был бы не нужен."""
    whole, rate = float(e['emitter_duration']), e['particles_per_second']
    if not e.get('is_infinite'):
        return births_of(e) or ([0.0] if np.max(rate) > 0 else [])
    due, births = 0.0, []
    for k in range(int(length * 240)):
        due += float(over(rate, (k + 0.5) / 240 % whole / whole)) / 240
        births += [(k + 1) / 240] * (int(due + 1e-9) - len(births))
    return births


PLANES = {'XYLock': ([1.0, 0.0, 0.0], [0.0, 1.0, 0.0]), 'XZLock': ([1.0, 0.0, 0.0], [0.0, 0.0, 1.0]), 'YZLock': ([0.0, 1.0, 0.0], [0.0, 0.0, 1.0])}
KNOTS = 96                                      # на столько частей делится жизнь частицы, чтобы сложить её путь


class Flock:
    """Частицы одного испускателя прежнего формата: каждая летит от места рождения по рядам скорости, растёт, крутится, тянется и гаснет.
    place(t) — место испускателя (кости — в мире), births — когда они рождаются, секунд от start."""

    def __init__(self, e, mesh, place, start, births, seed, size=1.0, stop=None):
        """size — во сколько раз крупнее сам объект."""
        n, rnd = len(births), np.random.default_rng(seed)
        num = lambda k, d=0.0: float(np.atleast_1d(e.get(k, d))[0])
        off = lambda k: (rnd.random(n) * 2 - 1) * num(k)       # разброс величины у каждой частицы свой, на всю жизнь
        self.e, self.mesh, self.start, births = e, mesh, start, np.asarray(births, float)
        self.born, self.life = start + births, num('particle_duration') * np.maximum(1 + off('particle_duration_variance'), 0.05)
        part = np.clip(births / max(num('emitter_duration'), 1e-6), 0, 1)      # доля круга испускателя
        self.stop, self.rush = stop, 0.0
        self.grow = np.atleast_1d(over(e['emit_scale'], part)) * np.ones(n) * size
        self.pos, way = np.zeros((n, 3)), np.zeros((n, 3))
        for i, t in enumerate(self.born):
            bones = np.asarray(place(t).bones, float)
            k = 0
            if e['kind'] == 'LineEmitter' and len(bones) > 1:
                x = rnd.random() * (len(bones) - 1)
                k = min(int(x), len(bones) - 2)
                self.pos[i] = bones[k] + (bones[k + 1] - bones[k]) * (x - k)
            else:
                self.pos[i] = bones[0]
            way[i] = bones[k + 1] - bones[k] if len(bones) > 1 else [0.0, 0.0, -1.0]
        way = G.unit(way)
        side = G.unit(np.cross(way, np.where(np.abs(way[:, 2:]) < 0.9, [[0.0, 0.0, 1.0]], [[1.0, 0.0, 0.0]])))
        turn, lean = (rnd.random((n, 1)) * 2 * math.pi, rnd.random((n, 1)) * num('scatter_cone_size'))
        self.way = way * np.cos(lean) + (side * np.cos(turn) + np.cross(way, side) * np.sin(turn)) * np.sin(lean)
        self.off = {k: off(k + '_variance') for k in ('velocity_along', 'velocity_up', 'scale', 'stretch', 'rotation_speed')}
        self.off['fall'] = off('up_acceleration_variance')
        self.chance, self.random_turn = rnd.random(n), rnd.random(n) * 2 * math.pi
        self.flip = np.stack([1.0 - 2.0 * ((rnd.random(n) < 0.5) & bool(e.get('random_flip_%s' % a))) for a in 'xy'], 1)
        self.grid = np.array([num('number_of_frames', 1) or 1, num('number_of_frames_y', 1) or 1])
        self.first = np.floor(rnd.random(n) * self.grid.prod())
        spin = rnd.normal(size=(2, n, 4))
        self.stand, self.axis = G.quat_rows(G.unit(spin[0])).reshape(n, 3, 3), G.unit(spin[1, :, :3])
        x = np.linspace(0.0, 1.0, KNOTS + 1)
        summed = lambda y: np.concatenate([[0.0], np.cumsum((y[1:] + y[:-1]) / 2) / KNOTS])
        row = lambda k: over(e.get(k, 0.0), x) * np.ones(KNOTS + 1)
        self.x, self.fell = x, summed(row('up_acceleration_graph'))
        self.paths = {k: summed(row(k)) for k in ('velocity_along', 'velocity_up', 'rotation_speed')}
        self.paths['fall'] = summed(self.fell)
        self.tint = over(e['emit_colour'], part).T if 'emit_colour' in e else None

    def lies(self):
        """Лежат ли частицы плашмя у самого пола — тогда они под всеми остальными."""
        return self.e.get('face_type') == 'XYLock'

    def snap(self, t):
        """Снимок для Swarm в мгновение t или None — в воздухе никого."""
        age = t - self.born
        if self.rush > 0 and self.stop is not None and t > self.stop:      # слой пропадает вместе с испускателем
            age = np.where(self.born <= self.stop, age + (t - self.stop) * (self.rush - 1), age)
        on = np.flatnonzero((age >= 0) & (age < self.life))
        if not len(on):
            return None
        e, life = self.e, self.life[on]
        x = age[on] / life
        went = lambda k: np.interp(x, self.x, self.paths[k])
        off = {k: v[on] for k, v in self.off.items()}
        along = life * (went('velocity_along') + off['velocity_along'] * x)
        up = life * (went('velocity_up') + off['velocity_up'] * x) + life ** 2 * (went('fall') + off['fall'] * x * x / 2)
        pos = self.pos[on] + self.way[on] * along[:, None] - np.outer(up, [0.0, 0.0, 1.0])
        wide = np.maximum(over(e['scale'], x) + off['scale'], 0.0) * self.grow[on]
        high = wide * np.maximum(over(e.get('stretch', 1.0), x) + off['stretch'], 0.0)
        angle = life * (went('rotation_speed') + off['rotation_speed'] * x)
        out = {'pos': pos, 'size': np.stack([wide, high], 1), 'chance': self.chance[on], 't': t, 'start': self.start, 'fade': 1.0,
               'shift': np.atleast_1d(e.get('particle_offset') or 0.0) * np.ones(2) if not e['mesh_filename'] else (0.0, 0.0)}
        out['colour'] = over(np.reshape(e['colour'], (-1, 4)), x).T if 'colour' in e else np.stack([np.ones_like(x)] * 3 + [over(e.get('opacity', 1.0), x) * np.ones_like(x)], 1)
        if self.tint is not None:
            out['colour'] = out['colour'] * self.tint[on]
        face, held = e.get('face_type'), bool(e.get('rotation_locked'))
        speed = self.way[on] * (over(e.get('velocity_along', 0.0), x) + off['velocity_along'])[:, None]
        speed -= np.outer(over(e.get('velocity_up', 0.0), x) + off['velocity_up'] + life * (np.interp(x, self.x, self.fell) + off['fall'] * x), [0.0, 0.0, 1.0])
        if face == 'FaceCamera':
            out['angle'], out['along'] = angle + (0.0 if held else self.random_turn[on]), speed if held else None
        elif face in PLANES:                                   # в плоскости объекта: повёрнута по движению или как придётся
            a, b = (np.array(v) for v in PLANES[face])
            out['angle'] = angle + (np.arctan2(-(speed @ a), speed @ b) if held else self.random_turn[on])
            out['axes'] = np.tile(np.stack([a, b, np.cross(a, b)]), (len(on), 1, 1))
        else:                                                  # свободна: стоит как придётся и крутится вокруг своей оси
            spin = G.quat_rows(G.quat_axis(self.axis[on], angle[:, None])).reshape(-1, 3, 3)
            out['angle'], out['axes'] = np.zeros(len(on)), self.stand[on] @ spin
        if self.grid.prod() > 1:
            speed = float(np.atleast_1d(e.get('anim_speed', 1.0))[0])
            k = np.floor(x * self.grid.prod() * speed)
            k = self.first[on] if not speed else np.minimum(k, self.grid.prod() - 1)
            cell = np.stack([k % self.grid[0], k // self.grid[0]], 1)[:, None]
            out['uv'] = ((self.mesh['uv'][None] - 0.5) * self.flip[on][:, None] + 0.5 + cell) / self.grid
        elif (self.flip[on] < 0).any():
            out['uv'] = (self.mesh['uv'][None] - 0.5) * self.flip[on][:, None] + 0.5
        return out


# ---------- что происходит в петле

STAMPS = 6                                      # столько разных всплесков считается на один эффект
ALIKE = 2                                       # …и столько разных снарядов на один и тот же полёт


class Cast:
    """То же у объекта, который играет по часам игры (Show.play)."""

    def __init__(self, ems):
        self.ems = ems


class Stamp:
    """Эффект на земле, посчитанный один раз в начале координат: одинаковых всплесков за удар бывает полсотни."""

    def __init__(self, kit, path, clip, rot, seed):
        self.ems = []
        for file, bones, t0, t1 in kit.thing(path).effects(clip):
            if file.lower().endswith('.pet'):
                place = X.Place((0.0, 0.0, 0.0), rot, bones=bones)
                seed += 1
                self.ems += kit.emitters(file, lambda t, p=place: p, t0, seed, t1, whole=t1 and t1 - t0)


POOL_ART = 180.0                                # на такой радиус нарисована лужа в материале (Global Radius)
POOL_IN = 0.3                                   # за столько секунд лужа проступает
ENDLESS = 20.0                                  # столько секунд работает испускатель, который никто не выключает
LEFT = 0.5                                      # столько после повторения петли ещё видно то, что осталось от прошлого круга
ABOVE = 2.0                                     # а то, что игра сама кладёт на землю, — чуть над ровным полом съёмки: вровень с ним его резало бы в полоску
GONE = 1e6                                      # во сколько раз быстрее доживают частицы слоя, который пропадает вместе с испускателем


def births_of(e, slow=1.0):
    """Когда рождаются частицы испускателя прежнего формата, секунд от его начала: по целой на каждую единицу, набранную рядом
    «частиц в секунду» за время испускателя. slow — во сколько раз испускатель растянут под свой объект."""
    whole = float(e['emitter_duration'])
    n = max(math.ceil(whole * 240), 1)
    due, births = 0.0, []
    for k in range(n):
        due += float(over(e['particles_per_second'], (k + 0.5) / n)) * whole / n
        births += [(k + 1) * whole / n * slow] * (int(due + 1e-9) - len(births))
    return births


BEADS = 4                                       # сколько источников стоит вдоль светящегося луча
SHORT = 50.0                                    # короче луч в файле не бывает: дальше стоят только кости колец у его начала


def lamp_of(light, spot, start, end):
    """Источник света по полю light правила (light_of): spot(t) — где он; горит с start по end."""
    if light.get('line'):
        return L.Halo(spot, light['rgb'], light['radius'], light['line'], start, end)
    return L.Ember(spot, light['rgb'], light['radius'], start, end)


class Show:
    """Список того, что вылетает в петле: испускатели и ленты с их временем (часы петли, с)."""

    def __init__(self, kit, seed=7):
        self.kit, self.seed, self.items, self.n, self.said, self.fps = kit, seed, [], 0, [], 30.0
        self.stamps, self.used, self.lamps, self.unseen, self.worn = {}, {}, [], set(), set()

    def _seed(self):
        self.n += 1
        return self.seed * 1000 + self.n

    def frame(self, start, fps):
        """Кадр, с которого идёт всплеск, посчитанный от своего нуля: recipe 1 — следующий за его началом, 2 — ближайший к нему."""
        return int(math.ceil(start * fps - 1e-6)) if self.kit.lib.recipe == 1 else int(math.floor(start * fps + 0.5))

    def sources(self, fps):
        """[(испускатель, номер кадра, с которого он считается)] — в одном и том же порядке в каждом процессе."""
        out = [(what, int(math.ceil(start * fps - 1e-6))) for kind, start, what in self.items if kind == 'частицы']
        return out + [(e, 0) for stamps in self.stamps.values() for stamp in stamps for e in stamp.ems]

    def pet(self, path, place, start, end=None, only=None, whole=None):
        for e in () if path in self.unseen else self.kit.emitters(path, place, start, self._seed(), end, only, whole):
            self.items.append(('частицы', start, e))

    def old(self, path, place, start, length=None, size=1.0, whole=None):
        """Частицы прежнего формата: каждая — сетка или квадрат, который растёт, гаснет и листает кадры по своим рядам. length —
        сколько длится сам объект: испускатель с пометкой scale_duration_to_parent растянут на всё это время вместе с частицами.
        Файл, где хоть что-то летит, — целиком стаями (flock)."""
        if path in self.unseen:
            return
        if any(flies(e) or 'version' in e for e in self.kit.old(path)):
            return self.flock(path, place, start, length, size, whole)
        for k, e in enumerate(self.kit.old(path)):
            if (path, e['material']) in self.unseen:
                continue
            rnd = np.random.default_rng(self._seed())
            mesh = self.kit.mesh(e['mesh_filename']) if e['mesh_filename'] else D.CARD
            flat = mesh['pos'][:, [0, 2, 1]] * [1, 1, -1] if e['mesh_filename'] else mesh['pos']      # плоскость x–z кости (её y — вверх) — это пол
            shape = {'pos': flat, 'uv': mesh['uv'], 'nrm': np.tile([0.0, 0.0, -1.0], (len(flat), 1)), 'tan': np.tile([1.0, 0.0, 0.0, 1.0], (len(flat), 1)), 'tri': mesh['tri'], 'cuts': None}
            slow = 1.0
            if e.get('scale_duration_to_parent'):
                if length:
                    slow = length / float(e['emitter_duration'])
                else:
                    lost = self.kit.lib.skipped
                    lost[(path, 'scale_duration_to_parent')] = lost.get((path, 'scale_duration_to_parent'), 0) + 1
            births = births_of(e, slow)
            grid = np.array([float(e.get('number_of_frames') or 1), float(e.get('number_of_frames_y') or 1)])
            for n, t0 in enumerate(births):
                life = slow * float(e['particle_duration']) * (1 + (rnd.random() * 2 - 1) * float(e.get('particle_duration_variance') or 0))
                size = float(over(e['emit_scale'], t0 / (slow * float(e['emitter_duration']))))
                more = 1 + (rnd.random() * 2 - 1) * float(e.get('scale_variance') or 0) / max(float(np.max(e['scale'])), 1e-6)
                turn = (0.0 if e.get('rotation_locked') else rnd.random() * 2 * math.pi) if e.get('face_type') == 'XYLock' else 0.0
                flip = np.array([1.0 - 2.0 * (bool(e.get('random_flip_%s' % a)) and rnd.random() < 0.5) for a in 'xy'])
                skin = D.Skin(self.kit.lib, shape, e['material'], seed=self._seed(), mode=e.get('blend_type'), cull=bool(e['mesh_filename']))
                skin.lift, skin.order = LIFT, skin.order + k / 100 + min(n, 99) / 10000      # все лежат в одной плоскости: сверху тот, кто в файле и родился позже
                at = place(start + t0).bones[0]
                c, s = math.cos(turn), math.sin(turn)
                spun = flat @ np.array([[c, s, 0.0], [-s, c, 0.0], [0.0, 0.0, 1.0]])

                def state(t, t0=start + t0, life=life, size=size * more, at=at, spun=spun, flip=flip, e=e, uv=mesh['uv'], grid=grid):
                    x = (t - t0) / life
                    if not 0.0 <= x < 1.0:
                        return None
                    snap = {'local': spun, 'origin': at - [0.0, 0.0, LIFT], 'scale': float(over(e['scale'], x)) * size, 't': t, 'start': t0, 'fade': 1.0,
                            'colour': over(e['colour'], x) if 'colour' in e else [1.0, 1.0, 1.0, float(over(e.get('opacity', 1.0), x))]}
                    if grid.prod() > 1:
                        k = min(int(x * grid.prod() * float(e.get('anim_speed') or 1)), int(grid.prod()) - 1)
                        snap['uv'] = ((uv - 0.5) * flip + 0.5 + [k % grid[0], k // grid[0]]) / grid
                    return snap
                self.items.append(('сетка', start + t0, ([skin], state)))

    def flock(self, path, place, start, length=None, size=1.0, whole=None, again=None):
        """Частицы прежнего формата, которые летят, и все частицы версий 2–4: слой файла — одна стая. То, что лежит на полу, — под всеми
        остальными. length — через сколько секунд испускатель выключат, size — во сколько раз крупнее объект, whole — сколько длится событие с
        названным концом: на него растянуты испускатели с пометкой scale_duration_to_parent."""
        for k, e in enumerate(self.kit.old(path)):
            if (path, e['material']) in self.unseen:
                continue
            later, slow = 'version' in e, 1.0
            if later and whole and e.get('scale_duration_to_parent'):
                slow = whole / max(float(e['emitter_duration']), 1e-4)
            births = O.births(e, ENDLESS if length is None else length, slow, again) if later else flow_of(e, length or 0.0)
            if not births:
                continue
            mesh = self.kit.mesh(e['mesh_filename']) if e['mesh_filename'] else D.CARD
            stop = None if length is None else start + length
            flock = O.Flock(e, mesh, place, start, births, self._seed(), size, slow, stop) if later else Flock(e, mesh, place, start, births, self._seed(), size, stop)
            if (path, e['material'], 'stop') in self.unseen:
                flock.rush = GONE
            skin = D.Swarm(self.kit.lib, mesh, e['material'], seed=self._seed(), mode=e.get('blend_type'), cull=bool(e['mesh_filename']))
            skin.name = '%s #%d %s' % (path.rsplit('/', 1)[-1], k, e['material'].rsplit('/', 1)[-1])
            if flock.lies():
                up = min(max(float(flock.pos[:, 2].max()) + ABOVE, 0.0), LIFT) if later else LIFT
                skin.lift, skin.order, flock.pos[:, 2] = up, skin.order - 1 + k / 100, flock.pos[:, 2] - up
            if later and skin.mode in D.DARKENS:               # затемнение — под светом: на записи боя огонь того же эффекта оно не гасит
                skin.order = math.floor(skin.order) - 1.5
            self.items.append(('сетка', start + births[0], ([skin], flock.snap)))

    def ribbon(self, path, bones, start, end, root):
        """След между костями группы: bones(t) — их места в мире, след остаётся со start по end; root(t) — где сам их хозяин."""
        free, tied = Sweep(bones, start, end), Sweep(bones, start, end, root)
        for layer in self.kit.trail(path):
            sweep = tied if layer.get('locked_to_parent') == '1' else free
            t = (D.Ribbon if len(free.at(start)) > 1 else D.Trail)(self.kit.lib, layer, self._seed())
            t.name = 'след %s %s' % (path.rsplit('/', 1)[-1], layer['material'].rsplit('/', 1)[-1])
            self.items.append(('след', start, (t, sweep if isinstance(t, D.Ribbon) else Sweep(lambda x: bones(x)[0], start, end, sweep.root))))

    def actor(self, path, root, start, clip=None, end=None, since=None):
        """Объект эффекта, чьи кости движутся: его частицы и следы идут за ними. root(t) — где он сам, end — когда он исчезает, since —
        с какого мгновения он виден (петля из середины движения: что вылетело до неё, в неё не попадает)."""
        thing = self.kit.thing(path)
        end = start + thing.length(clip) if end is None else end
        for file, group, t0, t1 in thing.events(clip):
            whole = t1 and t1 - t0
            t0, t1 = start + t0, end if t1 is None else min(start + t1, end)
            if t0 >= end or since is not None and (t0 if file.lower().endswith('.pet') else t1) < since - 1e-6:
                continue
            t0 = t0 if since is None else max(t0, since)
            here = lambda t, g=group: thing.at(clip, g, t - start)
            if file.lower().endswith('.trl'):
                self.ribbon(file, lambda t, here=here: here(t) + root(t), t0, t1, root)
                continue
            self.pet(file, lambda t, here=here: X.Place(root(t), bones=here(t)), t0, t1, whole=whole)
            if self.kit.old(file):
                self.old(file, lambda t, here=here: X.Place(root(t), bones=here(t) + root(t)), t0, t1 - t0)

    def thing(self, path, pos, start, clip=None, rot=(0.0, 0.0, 0.0, 1.0)):
        """Объект эффекта, который встал на землю в точке pos."""
        at = np.array([pos[0], pos[1], 0.0])
        if self.kit.thing(path).moves(clip):
            if tuple(rot) != (0.0, 0.0, 0.0, 1.0):
                raise ValueError('объект %s с движущимися костями повёрнут — такого ещё не было' % path)
            return self.actor(path, lambda t: at, start, clip)
        if self.kit.thing(path).light:
            self.lamps.append(L.Flare(self.kit.thing(path).light, at, start))
        for file, bones, t0, _t1 in self.kit.thing(path).effects(clip):
            if file.lower().endswith('.pet') and self.kit.old(file):
                light = self.kit.thing(path).light
                self.old(file, lambda t, p=X.Place(at, bones=bones + at): p, start + t0, light and light['length'])
        key = (path, clip, tuple(rot))
        have, k = self.stamps.setdefault(key, []), self.used.get(key, 0)
        self.used[key] = k + 1
        if len(have) < STAMPS:
            have.append(Stamp(self.kit, path, clip, rot, self._seed() * 100))
        stamp = have[k % STAMPS]
        if stamp.ems:
            self.items.append(('всплеск', start, (stamp, np.array([pos[0], pos[1], 0.0]))))

    def play(self, path, place, start, spans, size=1.0, pace=1.0, same=None, ember=None, appear=None, reach=None):
        """Объект эффекта целиком — частицы, следы, сетка и свет — на часах игры. spans — что и когда он играет (Thing.spans), place(t) — где он:
        (точка, поворот); size — во сколько раз крупнее обычного, pace — во сколько раз быстрее идёт его анимация. Частицы перестают
        рождаться вместе с отрезком, который их включил, а рождённые доживают своё. same — (как он движется, сколько разных): у всех
        объектов, что движутся одинаково, частицы нового формата считаются один раз; начало тогда — ровно кадр. reach(t) — сколько единиц
        лучу до цели (ray)."""
        thing = self.kit.thing(path)
        start = self.frame(start, self.fps) / self.fps if same else start
        size, when, up = size * thing.size, lambda x: start + x / pace, np.array([0.0, 0.0, thing.lift])
        pull = lambda t: None if reach is None else reach(t) / size
        inside = lambda group, t: thing.where(group, (t - start) * pace, spans, pull(t))

        def here(t):
            at, turn = place(t)
            return np.asarray(at, float) + up, G.quat_rows(np.asarray(turn, float)[None]).reshape(3, 3)

        def world(group, t):
            at, rows = here(t)
            return size * (inside(group, t) @ rows) + at
        events = [(e['filename'], e.get('bone_group'), t0, t1, named) for e, t0, t1, named in thing.shows(spans)]
        fresh = [r for r in events if r[0].lower().endswith('.pet') and r[0] not in self.unseen and self.kit.pet(r[0])]
        if same:
            first = np.array([*np.asarray(place(start)[0], float)[:2], 0.0])
            key = path, tuple(spans), same, size, pace
            have, k = self.stamps.setdefault(key, []), self.used.get(key, 0)
            self.used[key] = k + 1
            if len(have) < same[-1]:
                ems, seed = [], self._seed() * 100
                for n, (file, group, t0, t1, named) in enumerate(fresh):
                    def home(t, g=group):
                        at, turn = place(start + t)
                        return X.Place(np.asarray(at, float) - first + up, turn, (size,) * 3, thing.where(g, t * pace, spans))
                    for lap, (t, only) in enumerate(self._rounds(thing, file, t0, t1, named, spans)):
                        ems += self.kit.emitters(file, home, t / pace, seed + n + 50 * lap, t1 / pace, only, (t1 - t0) / pace if named else None)
                have.append(Cast(ems))
            if have[k % same[-1]].ems:
                self.items.append(('всплеск', start, (have[k % same[-1]], first)))
        else:
            for file, group, t0, t1, named in fresh:
                for t, only in self._rounds(thing, file, t0, t1, named, spans):
                    self.pet(file, lambda t, g=group: X.Place(np.asarray(place(t)[0], float) + up, place(t)[1], (size,) * 3, inside(g, t)), when(t), when(t1), only, (t1 - t0) / pace if named else None)
        for file, group, t0, t1, named in events:
            if file.lower().endswith('.trl'):
                self.ribbon(file, lambda t, g=group: world(g, t), when(t0), when(t1), lambda t: here(t)[0])
            elif file not in self.unseen and self.kit.old(file):
                self.flock(file, lambda t, g=group: X.Place(bones=world(g, t)), when(t0), (t1 - t0) / pace, size, (t1 - t0) / pace if named else None,
                           None if named else (thing.round(t0, spans) or 0.0) / pace)
        for mesh, mat in self.kit.dress(path):
            skin = D.Skin(self.kit.lib, mesh, mat, seed=self._seed(), cull=True)
            skin.name = 'сетка %s %s' % (path.rsplit('/', 1)[-1], mat.rsplit('/', 1)[-1])

            def state(t, mesh=mesh):
                x = (t - start) * pace
                if not -1e-6 <= x < spans[-1][2]:
                    return None
                at, rows = here(t)
                local = thing.posed(mesh, x, spans, pull(t)) @ rows
                nrm, tan = D.axes_of(local, mesh['uv'], mesh['tri'], mesh['place'])
                clip, s0, s1 = next((s for s in spans if x < s[2] - 1e-9), spans[-1])
                long = max(thing.track(clip)[2], 1e-6)
                gone = x - s0
                return {'local': local, 'rows': rows, 'origin': at, 'scale': size, 't': t, 'start': when(s0), 'nrm': nrm, 'tan': tan,
                        'grow': None if reach is None else (1.0, pull(t) / thing.long, 1.0),
                        'fade': min(max(t - start, 0.0) / appear, 1.0) if appear else 1.0, **(thing.tint(mesh, x, spans) if self.kit.lib.recipe > 1 else {}),
                        'lines': {G.SHARE: (gone % long if gone > long + 1e-6 else gone) / long}}
            self.items.append(('сетка', start, ([skin], state)))
        self._shine(thing, spans, here, when, size, pace)
        if ember:                                              # раскалённый: светит всё время или до своего события until
            end = thing.moment(ember['until'], spans) if 'until' in ember else spans[-1][2]
            higher = np.array([0.0, 0.0, -float(ember.get('up') or 0.0)])
            self.lamps.append(lamp_of(ember, lambda t: world(ember['bone'], t).mean(0) + higher, when(0.0), when(end)))

    def _rounds(self, thing, file, t0, t1, named, spans):
        """Когда включить испускатели нового формата под событием: [(миг, какие; None — все)]. Событие из самого начала повторённого отрезка
        срабатывает на каждом его круге; тот, кто рожает без конца, от этого заново не начинает."""
        long = None if named else thing.round(t0, spans)
        some = [k for k, e in enumerate(self.kit.pet(file)) if not e.get('is_continuous')] if long and t1 - t0 > long + 1e-6 else []
        return [(t0, None)] + [(t0 + k * long, some) for k in range(1, math.ceil((t1 - t0) / long - 1e-6))] if some else [(t0, None)]

    def stay(self, path, at, start, spans, turn=(0.0, 0.0, 0.0, 1.0), ember=None, appear=None, size=1.0):
        """Объект, который встал на землю в точке at."""
        self.play(path, lambda t: (at, turn), start, spans, size, same=(tuple(turn), STAMPS), ember=ember, appear=appear)

    def ray(self, path, a, b, start, spans, light=None):
        """Луч из точки a(t) в точку b(t): объект стоит началом в первой, смотрит на вторую и растянут вдоль себя ровно до неё
        (Thing._pulled). light — чем он светит вокруг: источников BEADS, поровну по длине."""
        if self.kit.thing(path).long < SHORT:
            raise ValueError('луч %s: по файлу не видно, какой он длины' % path)
        self.play(path, lambda t: (a(t), turn_to(b(t) - a(t))), start, spans, reach=lambda t: float(np.linalg.norm(b(t) - a(t))))
        for k in range(BEADS) if light else ():
            part = dict(light, rgb=[x / BEADS for x in light['rgb']])
            self.lamps.append(lamp_of(part, lambda t, s=(k + 0.5) / BEADS: a(t) + (b(t) - a(t)) * s, start, start + spans[-1][2]))

    def wear(self, path, place, long, size=1.0):
        """Объект, который босс носит всё время петли длиной long секунд: его частицы переживают её конец и доживают своё в следующем круге —
        шва нет."""
        n = len(self.items)
        self.play(path, place, 0.0, self.kit.thing(path).spans(until=long), size)
        self.worn |= {id(what) for _kind, _start, what in self.items[n:]}

    def fly(self, row, flight, falls=True):
        """Снаряд (строка Projectiles) на часах игры: сам он в полёте, удар — на месте падения (falls)."""
        path = row['AOFiles'][0]
        thing, clip = self.kit.thing(path), (row.get('LoopAnimationIds') or [None])[0]
        clip = thing.pick(clip, self._seed) if self.kit.lib.recipe > 2 else clip
        same = tuple(np.round([*(flight.p1 - flight.p0), flight.p0[2], flight.T, flight.g[2]], 3))
        self.play(path, lambda t: (flight.at(t), turn_to(flight.way(t))), flight.t0, thing.spans([clip] if clip else None, flight.T), same=(same, ALIKE))
        for clip in (row.get('ImpactAnimationIds') or [])[:1] if falls else []:
            if thing.track(clip)[2] > 1e-6:
                self.stay(path, flight.p1, flight.t1, thing.spans([clip]))

    def _shine(self, thing, spans, here, when, size, pace):
        """Свет объекта, который играет по часам игры: дорожки его анимаций и свой блок Lights с переключениями."""
        for clip, s0, s1 in spans:
            base, begin, long = thing.track(clip)
            for light in thing.fires().get(base) or []:
                self.lamps.append(L.Flare(light, lambda t: (*here(t), size), when(s0), when(s1), begin, long, pace))
        turns = [(when(t0), e['state_name'], (t1 - t0) / pace if named else 0.0) for e, t0, t1, named in thing.shows(spans, ('LightStateEventType',))]

        def spot(t):
            if not when(0.0) <= t <= when(spans[-1][2]):
                return None
            at, rows = here(t)
            W = np.eye(4)
            W[:3, :3] = rows * size
            return W, at
        for light in thing.lamps:
            self.lamps.append(L.Lamp(light, spot, light['usual'], [r for r in turns if r[1] in light['states']]))

    def pool(self, path, pos, start, radius, clip=None):
        """Лужа на полу: сетка объекта и его частицы; появляется за POOL_IN секунд."""
        thing = self.kit.thing(path)
        scale = radius / POOL_ART
        at = np.array([pos[0], pos[1], 0.0])
        for sm in thing.skins:
            for mesh, mat in self.kit.skin(sm):
                skin = D.Skin(self.kit.lib, mesh, mat, seed=self._seed(), cull=True)
                self.items.append(('сетка', start, ([skin], lambda t, mesh=mesh: {
                    'local': mesh['pos'], 'origin': at, 'scale': scale, 't': t, 'start': start, 'fade': min((t - start) / POOL_IN, 1.0)})))
        for file, bones, t0, t1 in thing.effects(clip):
            if file.lower().endswith('.pet'):
                self.pet(file, lambda t, p=X.Place(at, bones=bones * scale): p, start + t0, t1 and start + t1, whole=t1 and t1 - t0)

    def glow(self, skins, local, start, end, lines):
        """Чем светит само тело на часах start…end: skins — [(номера вершин, Glow)], local(i) — вершины тела в кадре i и его
        место, lines — величины анимации по времени."""
        self.items.append(('тело', start, (skins, local, end, lines)))

    def shot(self, row, flight, land=(), falls=True):
        """Снаряд (строка Projectiles): тело и шлейф в полёте, удар — на месте падения (falls)."""
        for ao in row['AOFiles'][:1]:
            thing = self.kit.thing(ao)
            for clip in row.get('LoopAnimationIds') or [None]:
                for file, bones, t0, t1 in thing.effects(clip):
                    if file.lower().endswith('.pet'):
                        self.pet(file, flight.place(bones), flight.t0 + t0, flight.t1)
                    elif file.lower().endswith('.trl'):
                        self.trail(file, flight, bones)
            for clip in (row.get('ImpactAnimationIds') or [])[:1] if falls else []:
                self.thing(ao, flight.p1, flight.t1, clip)
        for ao in land:
            self.thing(ao, flight.p1, flight.t1)

    def trail(self, path, flight, bones):
        for layer in self.kit.trail(path):
            t = D.Trail(self.kit.lib, layer, self._seed())
            t.name = 'след ' + layer['material'].rsplit('/', 1)[-1]
            self.items.append(('след', flight.t0, (t, flight)))


# ---------- разбор петли

RECIPES = 1, 2, 3                               # каким рисованием снята связка (recipe_of): с другим номером её петли переснимаются
FRAMES = 'frames-fx'                            # папка готовых кадров рядом с кадрами тела
CODE = 'boss_fx.py', 'effect_draw.py', 'effect_graph.py', 'effect_light.py', 'effect_old.py', 'effect_sim.py'      # чем нарисованы готовые кадры
WORKERS_GAME, WORKERS_FREE = 2, 8               # рабочих процессов: идёт игра или нет
FAR = 600.0                                     # снаряд летит столько, сколько в игре до цели в шести метрах
REACH = 390.0                                   # …а падает ближе — чтобы удар был виден в кадре
AWAY = 1100.0                                   # …а выпущенный мимо цели улетает за край кадра
GRAVITY = 3000.0                                # дуга снаряда, у которого своей нет (projectile_ballistic_gravity_override)
UNIT = 10.0                                     # единица радиусов умений (0,1 м) в единицах модели


def stats_of(game, skill):
    """Постоянные числа умения: {стат: значение}."""
    row = game.table('GrantedEffectStatSets')[game.ge[skill]['StatSet']]
    ids = game.table('Stats')
    return {ids[i]['Id']: v for i, v in zip(row.get('ConstantStats') or [], row.get('ConstantStatsValues') or [])}


def flags_of(game, skill):
    """Признаки умения: имена статов без числа."""
    row = game.table('GrantedEffectStatSets')[game.ge[skill]['StatSet']]
    ids = game.table('Stats')
    return {ids[i]['Id'] for i in row.get('ImplicitStats') or []}


SHELLS = {'monster_mortar': 'MonsterMortar', 'monster_projectile_spell': 'MonsterProjectileSpell'}      # где записан снаряд у умения такого вида; у остальных — MonsterProjectileAttack


def shell_of(game, skill):
    """Строка, где записан снаряд умения. Номер SkillID в каждой таблице свой, поэтому таблицу называет вид умения."""
    own, kind = game.ge[skill], game.ge[skill].get('ActiveSkill')
    name = 'MonsterProjectileAttack' if kind is None else SHELLS.get(game.table('ActiveSkills')[kind]['Id'], 'MonsterProjectileAttack')
    return next(r for r in game.table(name) if r['Id'] == own['SkillID'])


def projectile_of(game, skill):
    """Снаряд умения — строка Projectiles."""
    return game.table('Projectiles')[shell_of(game, skill)['Projectile']]


def impact_of(game, skill):
    """Что умение ставит на землю: объекты эффекта удара по площади."""
    i = game.ge[skill]['SkillID']
    row = next((r for r in game.table('GeometryAttack') if r['Id'] == i), {})
    return [game.table('MiscAnimated')[a]['AOFile'] for a in row.get('Animation') or []]


def misc_of(game, name):
    """Объект эффекта по имени строки MiscAnimated."""
    for r in game.table('MiscAnimated'):
        if r['Id'] == name:
            return r['AOFile']
    raise KeyError('MiscAnimated ' + name)


def object_of(game, name):
    """Объект, который ставит сама игра (строка MiscObjects), — его файл .ao."""
    row = next((r for r in game.table('MiscObjects') if r['Id'] == name), None)
    if row is None:
        raise KeyError('MiscObjects ' + name)
    try:
        return re.search(r'animated_object\s*=\s*"([^"]+)"', game.files.text(row['EffectVirtualPath'] + '.ot')).group(1)
    except (KeyError, AttributeError):
        return row['EffectVirtualPath'] + '.ao'


def path_of(game, what):
    """Файл объекта, названного записью правила: object — строка MiscObjects, misc — MiscAnimated, ao — сам файл."""
    if 'ao' in what:
        game.files.text(what['ao'])                 # нет такого файла — отказ
        return what['ao']
    return object_of(game, what['object']) if 'object' in what else misc_of(game, what['misc'])


FIELDS = {'event', 'at', 'skill', 'misc', 'mark', 'land', 'reach', 'pool', 'light', 'why'}
SPOTS = {'event', 'at', 'object', 'misc', 'ao', 'projectile', 'skill', 'land', 'places', 'take', 'clips', 'until', 'after', 'end', 'then', 'ring', 'turn', 'aim', 'tilt', 'size', 'light', 'appear', 'why'}


LIGHTS = {'предмет': ({'bone'}, {'up', 'until', 'line'}), 'луч': (set(), {'line'}), 'удар': ({'line'}, {'up'})}


def light_of(light, kind):
    """Поле light записи правила — свет от раскалённого, без why; что в нём обязательно и что можно ещё, решает LIGHTS. У предмета bone
    — от какой группы его костей, up — на сколько выше неё, until — до какого своего события; line — ломаная силы [[секунда от появления,
    доля], …], без неё светит ровно (effect_light.Ember, Halo). Луч светит по всей длине: rgb — весь его свет. Удар — вспышка в его точке, на
    высоте up над полом."""
    must, line = {'rgb', 'radius', 'why'} | LIGHTS[kind][0], light.get('line')
    t = [x for x, _y in line or []]
    if not must <= set(light) or set(light) - must - LIGHTS[kind][1] or len(light['rgb']) != 3 or not float(light['radius']) > 0 or \
            line is not None and (len(t) < 2 or t != sorted(set(t)) or not all(0 <= y <= 1 for _x, y in line)):
        raise KeyError('поле light %s' % json.dumps(light, ensure_ascii=False))
    return {k: v for k, v in light.items() if k != 'why'}


def spot_of(game, what, places):
    """Запись правила с местами: где и сколько их, решает сервер игры, а в файлах этого нет — места, опоздания и число сняты с записи
    боя (effects.places). Встаёт объект (object — строка MiscObjects, misc — MiscAnimated, ao — сам файл: такого нет ни в одной таблице) или летит снаряд (projectile —
    строка Projectiles, skill — снаряд умения). Летит он в место, и там остаётся его удар (ImpactAnimation умения) и удары по земле из land
    (имена умений); а с ring — ring лучей по кругу из места, первый под углом turn; с aim — все они из точки события, а целят в круг радиусом
    aim вокруг места. take — какие из мест: номера или «turn» — своё
    место у каждого срабатывания события; clips, until и end — см. Thing.spans, until — событие анимации босса, after — через сколько
    секунд после него; then — объект, который появится там же, когда ударит этот (его событие contact); turn и tilt объекта — как он стоит (см. stand); size — во сколько раз он
    крупнее записанного в файлах: размер удара задаёт сервер; light — чем он светит
    вокруг, если раскалён (light_of); appear — за сколько секунд проступает его сетка."""
    flies = 'projectile' in what or 'skill' in what
    if set(what) - SPOTS or sum(k in what for k in ('object', 'misc', 'ao', 'projectile', 'skill')) != 1 or ('event' in what) == ('at' in what) or \
            'after' in what and 'until' not in what or flies and (set(what) & {'clips', 'until', 'end', 'then', 'tilt', 'size', 'light', 'appear'} or 'turn' in what and 'ring' not in what) or \
            'ring' in what and not flies or 'aim' in what and 'ring' not in what or 'land' in what and ('skill' not in what or 'ring' in what):
        raise KeyError('записи effects.hits с полями %s' % ', '.join(sorted(what)))
    spots, take = [[float(x) for x in (*p, 0.0)[:3]] for p in places[what['places']]['at']], what.get('take')
    out = {'event': what.get('event'), 'skill': None, 'thing': None, 'land': [], 'turns': take == 'turn',
           'places': spots if take in (None, 'turn') else [spots[i] for i in take], **({'at': float(what['at'])} if 'at' in what else {})}
    out.update({k: what[k] for k in ('clips', 'until', 'after', 'end', 'then', 'ring', 'turn', 'aim', 'tilt', 'size', 'appear') if k in what})
    if 'light' in what:
        out['light'] = light_of(what['light'], 'предмет')
    if flies:
        row = projectile_of(game, what['skill']) if 'skill' in what else next((r for r in game.table('Projectiles') if r['Id'] == what['projectile']), None)
        if row is None:
            raise KeyError('Projectiles ' + what['projectile'])
        out.update(thing={k: row.get(k) for k in ('AOFiles', 'LoopAnimationIds', 'ImpactAnimationIds')}, speed=float(row['ProjectileSpeed']))
        if 'skill' in what and 'ring' not in what:       # что остаётся на месте падения: своё у снаряда мортиры и удары по земле из land
            own = shell_of(game, what['skill']).get('ImpactAnimation')
            out['land'] = ([] if own is None else [game.table('MiscAnimated')[own]['AOFile']]) + [a for x in what.get('land') or [] for a in impact_of(game, x)]
    else:
        out['path'] = path_of(game, what)
    return out


RAYS = {'event', 'at', 'object', 'misc', 'ao', 'beam', 'way', 'from', 'to', 'clips', 'long', 'until', 'after', 'end', 'size', 'light', 'why'}


def ray_of(game, what, places, ways, groups):
    """Запись правила о луче или о предмете в пути. Луч (beam — строка MiscBeams) тянется из from в to: каждое — имя места
    (effects.places), пути (effects.ways) или группы костей босса (луч выходит из последней её кости), одно или списком — по лучу на каждое;
    одна цель годится всем. Предмет (object, misc или ao) едет путём way — по предмету на каждый путь имени. clips и end — как в spot_of; сколько
    длится — long секунд, или до события until (и after секунд после), или пока не кончится путь; light — чем светит вокруг (light_of)."""
    beam, moves = 'beam' in what, 'way' in what
    if set(what) - RAYS or beam == moves or ('event' in what) == ('at' in what) or 'long' in what and 'until' in what or 'after' in what and 'until' not in what or \
            beam and (not what.get('from') or not what.get('to') or set(what) & {'object', 'misc', 'ao', 'size'}) or moves and (sum(k in what for k in ('object', 'misc', 'ao')) != 1 or set(what) & {'from', 'to'}):
        raise KeyError('записи effects.hits с полями %s' % ', '.join(sorted(what)))

    def ends(names):
        out = []
        for name in [names] if isinstance(names, str) else names:
            found = [k for k, known in (('места', places), ('пути', ways), ('кости', groups)) if name in known]
            if len(found) != 1:
                raise KeyError('effects.hits: %s — %s' % (name, 'и ' + ' и '.join(found) if found else 'ни места, ни пути, ни группы костей'))
            if found[0] == 'места':
                out += [['место', *[float(x) for x in (*p, 0.0)[:3]], float(places[name].get('high') or 0.0)] for p in places[name]['at']]
            else:
                out += [['путь', w] for w in ways[name]] if found[0] == 'пути' else [['кость', name]]
        return out
    out = {'event': what.get('event'), 'skill': None, 'thing': None, 'land': [], **({'at': float(what['at'])} if 'at' in what else {})}
    out.update({k: what[k] for k in ('clips', 'long', 'until', 'after', 'end', 'size') if k in what})
    if 'light' in what:
        out['light'] = light_of(what['light'], 'предмет' if moves else 'луч')
    if moves:
        return dict(out, path=path_of(game, what), ways=[w for _k, w in ends(what['way'])])
    row = next((r for r in game.table('MiscBeams') if r['Id'] == what['beam']), None)
    if row is None:
        raise KeyError('MiscBeams ' + what['beam'])
    a, b = ends(what['from']), ends(what['to'])
    if len(b) not in (1, len(a)):
        raise KeyError('effects.hits: лучей %d, а целей %d' % (len(a), len(b)))
    return dict(out, path=game.table('MiscAnimated')[row['MiscAnimated']]['AOFile'], rays=[[x, b[i if len(b) > 1 else 0]] for i, x in enumerate(a)])


def ways_of(own):
    """effects.ways правила: {имя: {at: [путь], why}}, путь — узлы [секунд от события, x, y, высота над полом] от босса в начале анимации
    (вперёд — −y); между узлами предмет едет ровно."""
    out = {}
    for name, w in (own.get('ways') or {}).items():
        if set(w) != {'at', 'why'} or not w['at'] or not w['why'] or any(len(way) < 2 or any(len(x) != 4 for x in way) or sorted(x[0] for x in way) != [x[0] for x in way] for way in w['at']):
            raise KeyError('effects.ways: %s' % name)
        out[name] = [[[float(v) for v in x] for x in way] for way in w['at']]
    return out


def places_of(own):
    """effects.places правила: {имя: {at: [[x, y, опоздание — с]] от босса в начале анимации (вперёд — −y), hold — радиус на полу, который
    обязан видеть кадр, high — высота над полом (для концов луча), why}}."""
    out = own.get('places') or {}
    for name, p in out.items():
        if set(p) - {'at', 'hold', 'high', 'why'} or not p.get('at') or not p.get('why') or any(len(x) not in (2, 3) for x in p['at']):
            raise KeyError('effects.places: %s' % name)
    return out


def shot_of(game, what, places=(), ways=(), groups=()):
    """Одна запись правила (effects.hits) с числами из таблиц игры: чем бьёт, как летит, что ставит на землю. Мгновение — событие
    анимации (event) или секунды от её начала (at): второе — когда игра события не назвала, а запись боя показала."""
    if 'places' in what:
        return spot_of(game, what, places)
    if 'beam' in what or 'way' in what:
        return ray_of(game, what, places, ways, groups)
    if set(what) - FIELDS or not ('misc' in what or 'skill' in what) or ('event' in what) == ('at' in what) or 'light' in what and 'misc' not in what:
        raise KeyError('записи effects.hits с полями %s' % ', '.join(sorted(what)))
    out = {'event': what.get('event'), 'skill': what.get('skill'), 'thing': None, **({'at': float(what['at'])} if 'at' in what else {})}
    if 'misc' in what:                          # объект эффекта назван именем строки MiscAnimated, без умения
        return dict(out, land=[misc_of(game, what['misc'])], **({'light': light_of(what['light'], 'удар')} if 'light' in what else {}))
    skill, stat = what['skill'], stats_of(game, what['skill'])
    if what.get('mark'):
        return dict(out, land=impact_of(game, skill))
    if 'at' in what:                            # снаряду нужно место вылета, а его знает только событие
        raise KeyError('снаряд %s без события' % skill)
    row = projectile_of(game, skill)
    out.update(land=[a for x in what.get('land') or [] for a in impact_of(game, x)], reach=float(what.get('reach') or REACH),
               thing={k: row.get(k) for k in ('AOFiles', 'LoopAnimationIds', 'ImpactAnimationIds')}, speed=float(row['ProjectileSpeed']),
               gravity=float(stat.get('projectile_ballistic_gravity_override') or GRAVITY),
               spread=float(stat.get('projectile_spread_radius') or 0) * UNIT,
               ahead='projectile_uses_contact_direction' in flags_of(game, skill))      # летит куда выпущен, а не в цель
    if what.get('pool'):
        size = stats_of(game, what['pool']['skill'])['active_skill_base_area_of_effect_radius'] * UNIT
        out['pool'] = {'object': what['pool']['object'], 'size': size}
    return out


def moments_of(what, events, base, long):
    """Когда бьёт запись правила в отрезке анимации длиной long секунд: события с её именем, без события — названная секунда.
    Секунда мимо анимации — отказ."""
    if 'at' not in what:
        return [e for e in events if e.get('name') == what['event'] and float(e['time']) < long]
    if not 0 <= what['at'] < long:
        raise KeyError('%s: %.2f с — мимо анимации, она идёт %.2f' % (base, what['at'], long))
    return [{'time': what['at']}]


def shots_of(game, own, groups, *clips):
    """Записи правила для анимации (базовой или отрезка) — с числами игры. groups — группы костей босса."""
    hits, places, ways = own.get('hits') or {}, places_of(own), ways_of(own)
    return [shot_of(game, w, places, ways, groups) for w in next((hits[c] for c in clips if hits.get(c)), [])]


def recipe_of(own):
    """effects.recipe правила. 1 — рисование первых связок, оно же без записи. 2 — ближе к игре: рисунок за краем не повторяется
    там, где не повторяет игра (effect_graph._edges); в миг удара всё непрозрачное размыто (Pass.smears); сияние настоящей ширины и
    считается с картинки после волны (Scene.save); свой свет тело даёт одной стороной полых сеток; всплеск начинается с ближайшего
    кадра, а не со следующего (Show.frame); лента, сложенная пополам, закрывает сама себя, а не складывается (Ribbon.shade); граф
    знает поворот предмета (effect_graph._turned), неназванная картинка — чёрная (_picture), метка на земле поднята на своё «- Z Bias»
    (Pass._bias). 3 — то же, и след с trail_length кончается не дальше неё от лезвия (Trail.knots); объект, который анимация ставит на
    своей высоте или со своей анимацией, стоит там и играет её, а объект удара по земле смотрит от босса на свою точку; сияние у́же,
    и ближнее весит больше дальнего (WIDTH, GLOW), размытие не длиннее записи боя (WAVE); непрозрачность не выше единицы (Frame.add); доля из effects.glow
    действует и на слой без освещения (glow_of); испускатель с паузами молчит в них (Emitter.works); группы костей берутся и из сетки
    босса (groups_in); снаряд играет одну анимацию из своей группы (Thing.pick); известны графы effect_graph.SINCE."""
    if own.get('recipe', 1) not in RECIPES:
        raise KeyError('effects.recipe: %s' % own['recipe'])
    return own.get('recipe', 1)


def facts(game, plan, loop, body, rules):
    """Всё, что решает вид эффектов петли, кроме файлов игры: правило связки и числа таблиц. KeyError — правило называет то,
    чего в игре нет."""
    import boss_clips as bc
    own, zone, hits, packs = rules.get('effects') or {}, zone_path(game, plan), {}, {}
    real = groups_in(game.files, body, own, plan['variety'])
    known = {**real, **groups_of(own, real)}
    for clip in dict.fromkeys(c for c, _r in loop['seq'] if c != bc.UNDER):
        base = body.span(clip)[0]
        hits[clip], packs[clip] = shots_of(game, own, known, base, clip), (own.get('packs') or {}).get(base) or []
    out = {'recipe': recipe_of(own), 'zone': zone, 'hits': hits, 'packs': packs}
    if own.get('glow'):
        out['glow'] = sorted([*k, v] for k, v in glow_of(game.files, own).items())
    if own.get('shade'):
        out['shade'] = sorted([k, v] for k, v in shade_of(game.files, own).items())
        if matt_of(own):
            out['matt'] = sorted([k, v] for k, v in matt_of(own).items())
    if own.get('bright'):
        out['bright'] = sorted([k, v] for k, v in bright_of(game.files, own).items())
    if own.get('raw'):
        out['raw'] = raw_of(game.files, own)
    if own.get('dim'):
        out['dim'] = sorted([k, *v] for k, v in dim_of(game.files, own).items())
    if own.get('veil'):
        out['veil'] = sorted([k, *v] for k, v in veil_of(game.files, own).items())
    if own.get('away'):
        out['away'] = sorted([k, v] for k, v in away_of(game.files, own).items())
    if own.get('groups'):
        out['groups'] = groups_of(own, real)
    if own.get('floor'):
        out['floor'] = floor_of(own)
    if own.get('dust'):
        out['dust'] = dust_times(own)
    if own.get('dark'):
        out['dark'] = sorted(dark_of(own))
    if own.get('lamps'):
        out['lamps'] = states_of(own)
    if own.get('halo'):
        out['halo'] = halo_of(game.files, own)
    if own.get('carried'):
        out['carried'] = carried_of(game.files, own)
    if own.get('unseen'):
        out['unseen'] = sorted(unseen_of(game.files, own), key=lambda x: (x,) if isinstance(x, str) else x)
    if own.get('worn'):                         # новые поля — только у петель, где они есть: прежние не переснимать
        out['worn'] = worn_of(game.files, plan['variety'], own['worn'])
        if own['worn'] is not True:
            out['base'] = base_packs(game.files, plan['variety'], own['worn'])
    if plan.get('ribbons'):
        out['ribbons'] = True
    if own.get('acts'):
        acts = acts_of(plan['act_text'])
        out['acts'] = {b: acts[b] for b in sorted({body.span(c)[0] for c in hits}) if b in acts}
    return out


def glow_of(files, own):
    """effects.glow правила: {(материал, граф): доля его свечения} — где по файлам игры выходит ярче, чем на записи боя. Граф
    называют у добавок к телу: там в одном материале и глаза, и шея; у частиц доля одна на весь материал. У recipe 3 она действует
    и на цвет слоя, который рисуется без освещения: такой слой светит именно цветом."""
    out = {}
    for g in own.get('glow') or []:
        graph = g.get('graph') or ''
        if set(g) - {'material', 'graph', 'part', 'why'} or not 0 < float(g['part']) < 1 or graph not in files.text(g['material']):
            raise KeyError('запись effects.glow %s' % json.dumps(g, ensure_ascii=False))
        out[g['material'], graph] = float(g['part'])
    return out


def shade_of(files, own):
    """effects.shade правила: {материал: доля света съёмки}. Пол съёмки из материала вчетверо темнее земли игры, а свет ярче:
    серый камень, который на записи боя раза в три светлее земли рядом, на нашем полу горел бы белым."""
    out = {}
    for s in own.get('shade') or []:
        if set(s) - {'gloss'} != {'material', 'part', 'why'} or not 0 < float(s['part']) < 1 or not 0 <= float(s.get('gloss', 0)) < 1 or not files.text(s['material']):
            raise KeyError('запись effects.shade %s' % json.dumps(s, ensure_ascii=False))
        out[s['material']] = float(s['part'])
    return out


def matt_of(own):
    """gloss записей effects.shade: {материал: доля блика}. Блик от света съёмки не уменьшается вместе с part: шершавый тёмный камень
    он красит в серый, а на записи боя тот не блестит."""
    return {s['material']: float(s['gloss']) for s in own.get('shade') or [] if 'gloss' in s}


def dim_of(files, own):
    """effects.dim правила: {материал тела: (доля света съёмки, что ведёт свечение)}. Арена боя темна, и накалённая часть тела видна сама; под
    светом съёмки то же свечение тонет. Пока часть светит, свет съёмки на ней убывает до part: by — величина анимации (TimelineFloat) или
    «pack» — плотность прохода, который добавка рисует поверх тела."""
    out = {}
    for d in own.get('dim') or []:
        if set(d) != {'material', 'part', 'by', 'why'} or not 0 <= float(d['part']) < 1 or not d['by'] or not files.text(d['material']) or d['material'] in out:
            raise KeyError('запись effects.dim %s' % json.dumps(d, ensure_ascii=False))
        out[d['material']] = float(d['part']), d['by']
    return out


def bright_of(files, own):
    """effects.bright правила: {материал: во сколько раз он ярче} — слой, который по файлам игры выходит темнее, чем на записи боя."""
    out = {}
    for b in own.get('bright') or []:
        if set(b) != {'material', 'times', 'why'} or not 1 < float(b['times']) <= 10 or not files.text(b['material']):
            raise KeyError('запись effects.bright %s' % json.dumps(b, ensure_ascii=False))
        out[b['material']] = float(b['times'])
    return out


def raw_of(files, own):
    """effects.raw правила: материалы, чьи картинки игра показывает как есть, без пересчёта из sRGB: на записи боя слой ярче в 3–6 раз, а
    светлое в его рисунке шире. По файлам их не отличить (пометка и формат бывают те же у слоёв, которым пересчёт нужен)."""
    out = []
    for r in own.get('raw') or []:
        if set(r) != {'material', 'why'} or not files.text(r['material']):
            raise KeyError('запись effects.raw %s' % json.dumps(r, ensure_ascii=False))
        out.append(r['material'])
    return sorted(out)


def veil_of(files, own):
    """effects.veil правила: {материал: (r, g, b)} — слой, который по файлам игры чёрный, на записи боя не темнее этого цвета: его
    затягивают отражённый свет и туман арены, которых у съёмки нет."""
    out = {}
    for v in own.get('veil') or []:
        if set(v) != {'material', 'rgb', 'why'} or len(v['rgb']) != 3 or not 0 < max(v['rgb']) <= 0.1 or min(v['rgb']) < 0 or not files.text(v['material']):
            raise KeyError('запись effects.veil %s' % json.dumps(v, ensure_ascii=False))
        out[v['material']] = tuple(float(x) for x in v['rgb'])
    return out


def groups_in(files, body, own, variety):
    """Группы костей босса, на которых стоят эффекты: из его .ao, а с recipe 3 — и те, что записаны только в его сетке (.sm)."""
    import boss_clips as bc
    return {**bc.skin_groups(files, variety['AOFiles'][0]), **body.groups} if recipe_of(own) > 2 else body.groups


def groups_of(own, known, bones=None):
    """effects.groups правила: {группа: [кости]} — группа, которую событие эффекта называет, а в файлах босса (known) её нет: где стоит
    такой эффект, видно по записи боя. bones — кости скелета, если они уже известны."""
    out = {}
    for g in own.get('groups') or []:
        if set(g) != {'group', 'bones', 'why'} or g['group'] in known or not g['bones'] or bones is not None and set(g['bones']) - set(bones):
            raise KeyError('запись effects.groups %s' % json.dumps(g, ensure_ascii=False))
        out[g['group']] = list(g['bones'])
    return out


def away_of(files, own):
    """effects.away правила: {материал: сколько единиц от начала карты до арены}. Есть графы, где место точки на карте смешано с местом в самой
    модели: чем дальше арена от начала карты, тем сильнее там светится то, что смотрит на зрителя. У съёмки начало карты — под боссом."""
    out = {}
    for a in own.get('away') or []:
        if set(a) != {'material', 'units', 'why'} or not 100 <= float(a['units']) <= 50000 or not files.text(a['material']):
            raise KeyError('запись effects.away %s' % json.dumps(a, ensure_ascii=False))
        out[a['material']] = float(a['units'])
    return out


def floor_of(own):
    """effects.floor правила {times, why}: во сколько раз собственное сияние лежащего на полу (трещины, метки) ярче записанного в файлах игры.
    Нет записи — None, общая мера effect_draw.OVER; 1 — где на записи боя яркость та же, что в файлах. У связки с этой записью то, что
    игра кладёт на землю, приподнято над полом съёмки на ABOVE."""
    f = own.get('floor')
    if not f:
        return None
    if set(f) != {'times', 'why'} or not 0 < float(f['times']) <= 10:
        raise KeyError('запись effects.floor %s' % json.dumps(f, ensure_ascii=False))
    return float(f['times'])


def dust_times(own):
    """effects.dust правила {times, why}: во сколько раз поднятая пыль ярче обычной (effect_graph.DUST) — где на записи боя она против
    земли рядом светлее, чем вышло бы на нашем полу. Нет записи — 1."""
    d = own.get('dust')
    if not d:
        return 1.0
    if set(d) != {'times', 'why'} or not 0 < float(d['times']) <= 10:
        raise KeyError('запись effects.dust %s' % json.dumps(d, ensure_ascii=False))
    return float(d['times'])


def acts_of(text):
    """Объекты эффектов из файла действий: {анимация тела: [(объект .ao, его анимация | None)]}."""
    out = {}
    for m in re.finditer(r'^\s*\w+\s*=\s*"([^"]+)"[^;\n]*?effect(?:_detached)?\s+"([^"]+)"(?:\s+"([^"]+)")?', re.sub(r'//.*', '', text), re.M):
        for clip in m.group(1).split(','):
            row = m.group(2), m.group(3)
            if row not in out.setdefault(clip.strip(), []):
                out[clip.strip()].append(row)
    return out


def dark_of(own):
    """effects.dark правила: {кость} — источники света босса, которых на записи боя не видно, хотя в файле они горят."""
    for d in own.get('dark') or []:
        if set(d) != {'bone', 'why'} or not d['bone']:
            raise KeyError('запись effects.dark %s' % json.dumps(d, ensure_ascii=False))
    return {d['bone'] for d in own.get('dark') or []}


def states_of(own):
    """effects.lamps правила: {кость: состояние}, в котором её источник света горит в бою, — когда включает его не анимация, а сценарий
    босса (.ot: SetLightState). Кость без такого источника — отказ (lamps_on)."""
    for d in own.get('lamps') or []:
        if set(d) != {'bone', 'state', 'why'} or not d['bone']:
            raise KeyError('запись effects.lamps %s' % json.dumps(d, ensure_ascii=False))
    return {d['bone']: d['state'] for d in own.get('lamps') or []}


def halo_of(files, own):
    """effects.halo правила: отсвет добавки к телу (эффект-пака) — [{pack, group — у какой группы костей, by — сдвиг от неё в осях босса
    [вбок, вперёд — минус, вверх], rgb, radius, line — ломаная силы [[секунда от включения, доля], …]}]. Без why — оно для людей."""
    out = []
    for h in own.get('halo') or []:
        t = [x for x, _y in h.get('line') or []]
        if set(h) != {'pack', 'group', 'by', 'rgb', 'radius', 'line', 'why'} or len(h['rgb']) != 3 or len(h['by']) != 3 or not 0 < float(h['radius']) or len(t) < 2 or t != sorted(set(t)) \
                or not all(0 <= y <= 1 for _x, y in h['line']) or not files.text(h['pack']):
            raise KeyError('запись effects.halo %s' % json.dumps(h, ensure_ascii=False))
        out.append({k: v for k, v in h.items() if k != 'why'})
    return out


def carried_of(files, own):
    """effects.carried правила: {объект, который босс носит: {by, light}} — что в нём файл игры говорит не всё. by — [вбок, вперёд — минус]: на
    сколько он на записи боя стоит в стороне от места, названного файлом; light — чем он светит вокруг, если раскалён (light_of)."""
    out = {}
    for d in own.get('carried') or []:
        if not {'object', 'why'} < set(d) <= {'object', 'why', 'by', 'light'} or 'by' in d and (len(d['by']) != 2 or not any(d['by'])) or \
                not files.text(d['object']) or d['object'] in out:
            raise KeyError('запись effects.carried %s' % json.dumps(d, ensure_ascii=False))
        out[d['object']] = {**({'by': [float(x) for x in d['by']]} if 'by' in d else {}), **({'light': light_of(d['light'], 'предмет')} if 'light' in d else {})}
    return out


def unseen_of(files, own):
    """effects.unseen правила: {файл частиц} — всплески, которых на записи боя не видно: в темноте боя они не ярче земли, а на
    ровном полу съёмки торчат. С полем material не видно одного слоя: {(файл, материал)} — так называют слои файлов прежнего
    формата; after: «stop» — {(файл, материал, 'stop')}: слой виден, пока его испускатель включён, и сразу пропадает вместе с ним.
    Файл или слой, которого в игре нет, — отказ."""
    out = set()
    for u in own.get('unseen') or []:
        text = files.text(u['file']) if set(u) - {'material', 'after'} == {'file', 'why'} else ''
        if not text or 'material' in u and u['material'] not in {e['material'] for e in old_pet(text)} or 'after' in u and ('material' not in u or u['after'] != 'stop'):
            raise KeyError('запись effects.unseen %s' % json.dumps(u, ensure_ascii=False))
        out.add((u['file'], *(u[k] for k in ('material', 'after') if k in u)) if 'material' in u else u['file'])
    return out


def bodies_of(text, name):
    """Тела всех «name = { … }» сценария (.ot) — со скобками внутри."""
    out = []
    for m in re.finditer(r'\b%s\s*=\s*\{' % name, text):
        deep, i = 1, m.end()
        while deep and i < len(text):
            deep += {'{': 1, '}': -1}.get(text[i], 0)
            i += 1
        out.append(text[m.end():i - 1])
    return out


def base_packs(files, variety, worn):
    """Эффект-паки, которые сценарий монстра (.ot) держит на нём весь бой. effects.worn правила: true — те, что он включает живому
    (on_spawned_alive), имя — те, что включает в состоянии с этим именем (create_state_<имя>_1): свои и у функции, которую он зовёт."""
    text, out = files.text(variety['BaseMonsterTypeIndex'] + '.ot'), []
    for what in bodies_of(text, 'on_spawned_alive' if worn is True else 'create_state_%s_1' % re.escape(worn)):
        for call in re.findall(r'\bCall\(\s*(\w+)', what):
            what += ''.join(bodies_of(text, call))
        out += re.findall(r"\bAddEffectPack\(\s*'([^']+)'", what)
    if not out:
        raise KeyError('effects.worn: сценарий %s ничего не надевает на живого' % variety['BaseMonsterTypeIndex'])
    return list(dict.fromkeys(out))


def worn_of(files, variety, worn=True):
    """Что монстр носит с самого появления: [(кость, объект)] из эффект-паков base_packs."""
    out = [x for pack in base_packs(files, variety, worn) for x in re.findall(r'^\s*AttachedObject\s+"([^"]+)"\s+"([^"]+)"', files.text(pack), re.M)]
    if not out:
        raise KeyError('effects.worn: сценарий %s ничего не надевает на живого' % variety['BaseMonsterTypeIndex'])
    return out


def strewn_of(files, path, groups, seed=0):
    """Частицы и следы, которые эффект-пак (.epk) рассыпает по телу: [(файл, группа костей)] — у каждой группы, чьё имя подходит под
    образец, они свои; с «limit a b» — не у всех, а у стольких наугад, от a до b. Красную вспышку метки рисует съёмка."""
    if 'unblockable' in path.lower():
        return []
    out, rnd = [], np.random.default_rng([seed, len(path)])
    for pattern, file, low, high in re.findall(r'^\s*(?:ParticleEffect|TrailEffect)\s+"([^"]+)"\s+"([^"]+)"(?:\s+"limit"\s+(\d+)\s+(\d+))?', files.text(path), re.M):
        its = [g for g in groups if any(fnmatch.fnmatchcase(g, p.strip()) for p in pattern.split(','))]
        if high and len(its) > int(low):
            its = [its[k] for k in sorted(rnd.choice(len(its), min(int(rnd.integers(int(low), int(high) + 1)), len(its)), replace=False))]
        out += [(file, g) for g in its]
    return out


def trailing_of(kit, held):
    """Что тянется весь бой за вещами на боссе (continuous_effect их .ao): [(кость, точки в осях вещи, файл)]. held — [(кость, объект)]; группы
    точек неподвижной вещи лежат в её сетке (boss_model.fmt_groups)."""
    import boss_clips as bc
    out = []
    for bone, obj in held:
        text = '\n'.join(bc.ao_chain(kit.files, obj)) if obj.lower().endswith('.ao') else ''
        for group, file in re.findall(r'\bcontinuous_effect\s*=\s*"(\S+)\s+([^"]+)"', text):
            mesh = kit.reader.ao_info(obj)['fixed']
            points = boss_model.fmt_groups(kit.files.get(mesh), mesh).get(group) if mesh else None
            if points is None:
                kit.lib.skipped[(obj, 'постоянный эффект: группы %s у вещи не видно' % group)] = 1
                continue
            out.append((bone, points, file.strip()))
    return out


def packs_of(files, path):
    """Что эффект-пак (.epk) добавляет к телу: [(материал, отдельным ли проходом)] — «is_main»: false рисует тело ещё раз поверх, иначе
    графы дописаны к его материалу; «StandAlone» — тоже поверх, но одним своим материалом. Метку «нельзя заблокировать» рисует съёмка."""
    if 'unblockable' in path.lower():
        return []
    text = files.text(path)
    m = re.search(r'RenderPasses\s*(\{.*?\n\})', text, re.S) or re.search(r'RenderPasses\s*(\{.*\})', text, re.S)
    return [(p['filename'], D.ALONE if p['type'].lower() == 'standalone' else p.get('is_main') is False)
            for p in (json.loads(m.group(1)).get('passes') if m else None) or [] if str(p.get('type')).lower() in ('append', 'standalone')]


def line_of(text):
    """Кривая величины анимации: «сколько время значение способ …» → значение по времени."""
    w, i, pts = text.split(), 1, []
    while i + 2 < len(w):
        pts.append({'time': float(w[i]), 'value': float(w[i + 1]), 'type': w[i + 2]})
        i += 3
        if pts[-1]['type'] == 'Custom':                        # свой наклон слева и справа
            pts[-1].update(left_dt=float(w[i]), right_dt=float(w[i + 1]))
            i += 2
    line = G.Curve({'points': pts})
    return lambda x: float(line.at(x))


def whole_of(reader, skeleton, clip):
    """Сколько секунд идёт анимация скелета целиком."""
    sk = reader.skeleton(skeleton, clip)
    return max((float(k[-1, 0]) for tr in sk['tracks'].values() for k in tr if k is not None and len(k)), default=0.0) / float(sk['anim']['fps'] or 30) or 1.0


def skins_on(kit, plan, body, loop, scene):
    """Части тела с их материалами: [(номера вершин снимка, сетка, материал)] — в том порядке, в каком их выгрузила съёмка."""
    import boss_clips as bc
    ao, rd = plan['variety']['AOFiles'][0], kit.reader
    base, shift, _e = body.span(next(c for c, _r in loop['seq'] if c != bc.UNDER))
    parts = rd.parts_of(ao, base, shift, skin_sm=plan['skin'], extra=bc.extras(plan, loop))
    texs = list(dict.fromkeys((p['texture'], p.get('cutout', False)) for p in parts))
    mats = {}
    for sm in dict.fromkeys(p['from'] for p in parts if str(p.get('from')).endswith('.sm')):
        for mat, _n in rd.sm_info(sm)[1]:
            mats.setdefault(rd.colour_texture(mat), mat)
    for p in parts if kit.lib.recipe > 2 else ():             # и неподвижные вещи: косы Тариэля светят сами
        mats.setdefault(p['texture'], p['mat'])
    z = np.load(scene.folder / 'anim.npz')
    raw = np.concatenate([p['raw'][np.unique(p['faces'])] for p in parts])      # те же точки до костей: по ним считают материалы
    if len(raw) != z['frames'].shape[1]:
        raise ValueError('части тела не те, что в снимке: %d точек, в снимке %d' % (len(raw), z['frames'].shape[1]))
    out = []
    for i, (tex, _c) in enumerate(texs):
        if tex not in mats:
            continue
        v, back = np.unique(z['faces'][z['mats'] == i], return_inverse=True)
        out.append((v, {'pos': None, 'raw': raw[v], 'uv': z['uv'][v] * [1, -1], 'tri': back.reshape(-1, 3), 'cuts': None, 'size': plan.get('size')}, mats[tex]))
    return out


def dust_of(files, path):
    """Цвет пыли из настроек зоны (.env) или None. Больше отсюда не брать ничего: в отпечатке петли — только он (boss_clips.print_of)."""
    import boss_clips as bc
    try:
        dust = bc.dust_in(files.text(path))
    except KeyError:
        return None
    return tuple(dust) if dust else None


def zone_path(game, plan):
    """Файл настроек (.env) места, где стоит босс, — первый, у которого есть цвет пыли: сперва места, которые называют его
    своим боссом, за ними — места из расчёта (стражей храма Атзири своими не называет ни одно); серая пыль там — та же, что
    без настроек. Нет такого — None."""
    who, areas = plan['variety']['_index'], game.table('WorldAreas')
    own = [a for a in areas if who in (a.get('Bosses_MonsterVarietiesKeys') or [])]
    where = [x.get('zone') for p in plan.get('pages') or () for x in game.calc.get(p, {}).get('places') or ()]
    for area in own + [a for i in where for a in areas if a.get('Id') == i]:
        if area.get('Environment') is not None:
            path = game.table('Environments')[area['Environment']]['Base_ENVFile']
            dust = dust_of(game.files, path)
            if dust:
                return path if area in own or max(dust) > min(dust) else None
    return None


def lamps_on(kit, ao, spans, names, root, length, dark=(), size=1.0, fight=None, sockets=None):
    """Свет на самом боссе: источники его объекта и прикреплённых к нему (лампа на голове) — с переключением по анимациям.
    Обычное состояние — то, в которое лампу возвращают после ударов; иначе то, с которым босс появляется. dark — кости, чьи
    источники правило гасит, fight — {кость: состояние}, в котором её первый источник горит весь бой; кости без источника — отказ."""
    import boss_clips as bc
    found, turns, fight = [], {}, dict(fight or {})
    for text in bc.ao_chain(kit.files, ao):
        found += [(light, light['bone'], None) for light in L.lights_in(text)]
        for bone, obj in L.attached_in(text):
            for more in bc.ao_chain(kit.files, obj):
                found += [(light, light['bone'] if light['bone'] in names else bone, obj) for light in L.lights_in(more)]
        for clip, end, lamp, state, sec in L.turns_in(text):
            turns.setdefault((clip, end, lamp), (state, sec))      # свой файл важнее того, который он расширяет
    if set(dark) - {bone for _light, bone, _obj in found}:
        raise KeyError('effects.dark: на %s нет источника света' % ', '.join(sorted(set(dark) - {bone for _light, bone, _obj in found})))
    out = []
    for light, bone, obj in found:
        if bone in dark:
            continue
        own = {(clip, end): v for (clip, end, lamp), v in turns.items() if lamp == obj and v[0] in light['states']}
        lit = fight.pop(bone) if fight.get(bone) in light['states'] else None      # один и тот же объект бывает прикреплён дважды: включают первый
        bone, by = (sockets or {}).get(bone, (bone, None)) if lit is not None and bone not in names else (bone, None)
        back = [v[0] for (clip, end), v in own.items() if end] or [v[0] for (clip, end), v in own.items() if clip.startswith(('emerge', 'spawn'))]
        when = []
        for _s0, s1, base, _pose, zero in spans:
            when += [(zero,) + own[base, False]] if (base, False) in own else []
            when += [(s1,) + own[base, True]] if (base, True) in own and s1 < length - 1e-6 else []

        def place(t, bone=bone, by=by):
            for s0, s1, _base, pose, _zero in spans:
                if bone in names and s0 - 1e-6 <= t <= s1 + 1e-6:
                    W = pose(t)[names.index(bone)]
                    if by is not None:                         # место названо не костью, а точкой на ней
                        W = np.concatenate([W[:3], [np.append(np.asarray(by, float) @ W[:3, :3] + W[3, :3], 1.0)]])
                    return W * [size, size, size, 1.0], root(t)
            return None
        out.append(L.Lamp(light, place, lit if lit is not None else max(back, key=back.count) if back else light['usual'], when, length))
    if fight:
        raise KeyError('effects.lamps: на %s нет источника с таким состоянием' % ', '.join(sorted(fight)))
    return out


def end_at(end, origin, t0, blade):
    """Где в миг t петли конец луча (или предмет в пути): место на полу или над ним, путь с мгновения t0, кость босса."""
    kind, v = end[0], end[1:]
    if kind == 'место':
        at = origin + [v[0], v[1], -v[3]]
        return lambda t: at
    if kind == 'путь':
        way = np.asarray(v[0], float) * [1.0, 1.0, 1.0, -1.0]
        return lambda t: origin + [np.interp(t - t0, way[:, 0], way[:, k]) for k in (1, 2, 3)]
    return lambda t: blade(v[0], t)[-1]


def stretch(show, what, hits, events, origin, s0, blade):
    """Запись правила о лучах или предметах в пути (ray_of): каждый срабатывает на событие анимации — место со своим опозданием, путь со
    своего первого узла."""
    thing, till = show.kit.thing(what['path']), None
    if what.get('until'):
        till = next((s0 + float(e['time']) + float(what.get('after') or 0.0) for e in events if e.get('name') == what['until']), None)
        if till is None:
            raise KeyError('until: у анимации нет события %s' % what['until'])
    for e in hits:
        t0 = s0 + float(e['time'])
        for row in what.get('rays') or [[['путь', w]] for w in what['ways']]:
            late = [x[3] if x[0] == 'место' else x[1][0][0] if x[0] == 'путь' else 0.0 for x in row]
            t = t0 + max(late)
            gone = [t0 + x[1][-1][0] for x in row if x[0] == 'путь']
            stop = t + float(what['long']) if 'long' in what else till if till is not None else min(gone) if gone else None
            spans = thing.spans(what.get('clips'), None if stop is None else stop - t, what.get('end'))
            ends = [end_at(x, origin, t0, blade) for x in row]
            if len(ends) == 2:
                show.ray(what['path'], *ends, t, spans, what.get('light'))
            else:
                show.play(what['path'], lambda x, at=ends[0]: (at(x), (0.0, 0.0, 0.0, 1.0)), t, spans, float(what.get('size') or 1.0), ember=what.get('light'))


def settle(show, what, hits, events, origin, s0, size):
    """Запись правила с местами: на каждом встаёт её объект (или туда летит снаряд) — по событию анимации и со своим опозданием."""
    kit, till = show.kit, None
    if what.get('until'):
        till = next((s0 + float(e['time']) + float(what.get('after') or 0.0) for e in events if e.get('name') == what['until']), None)
        if till is None:
            raise KeyError('until: у анимации нет события %s' % what['until'])
    if what['turns'] and len(hits) > len(what['places']):
        raise KeyError('take: событие %s срабатывает %d раз, а мест %d' % (what['event'], len(hits), len(what['places'])))
    for k, e in enumerate(hits):
        for x, y, wait in what['places'][k:k + 1] if what['turns'] else what['places']:
            t, at, hand = s0 + float(e['time']) + wait, origin + [x, y, 0.0], np.asarray(e.get('position') or [0, 0, 0], float)
            if what['thing'] is None:
                thing = kit.thing(what['path'])
                spans = thing.spans(what.get('clips'), None if till is None else till + wait - t, what.get('end'))
                turn, big = float(what.get('turn') or 0.0), float(what.get('size') or 1.0)
                show.stay(what['path'], at, t, spans, stand(turn, float(what.get('tilt') or 0.0)), what.get('light'), what.get('appear'), big)
                if what.get('then'):
                    show.stay(what['then'], at, t + thing.moment('contact', spans), kit.thing(what['then']).spans(), stand(turn), size=big)
            elif what.get('ring'):                              # лучи по кругу — на той высоте, где их выпускает событие
                for n in range(what['ring']):
                    a = math.radians(float(what.get('turn') or 0.0) + 360.0 * n / what['ring'])
                    p0, way = at + [0.0, 0.0, hand[2]], np.array([math.sin(a), -math.cos(a), 0.0])
                    if what.get('aim'):                         # все вылетают из точки события, а целят в круг вокруг места
                        p0 = origin + hand * size
                        way = (at + way * float(what['aim']) - p0) * [1.0, 1.0, 0.0]
                        way = way / np.linalg.norm(way)
                    show.fly(what['thing'], Flight(p0, p0 + way * AWAY, t, AWAY / what['speed'], 0.0), False)
            else:
                p0 = origin + hand * size
                flight = Flight(p0, at, t, np.linalg.norm(at - p0) / what['speed'], 0.0)
                show.fly(what['thing'], flight)
                for a in what['land']:
                    show.stay(a, at, flight.t1, kit.thing(a).spans(), stand())


def carry(show, e, root, t, stop, size, bone_at=None, by=(0.0, 0.0), light=None):
    """Объект, который босс носит, пока идёт движение (событие AttachedAnimatedObject): стоит у его корня и едет с ним; объект без конца,
    повешенный на кость (шаг ладони), остаётся там, где кость была в этот миг: bone_at(кость, t) — её матрица; by и light — поправки правила (carried_of)."""
    thing, bone, own = show.kit.thing(e['filename']), (e.get('from') or {}).get('parent_bone', '<root>'), e.get('offset') or {}
    grow = own.get('scale') or [1.0]
    if max(grow) - min(grow) > 1e-6 or 'rotation' in own or bone != '<root>' and 'end_time' in e:
        raise ValueError('объект %s на кости %s — такого ещё не было' % (e['filename'], bone))
    long = thing.spans([e['animation']] if e.get('animation') else None)[-1][2]
    pace = long / max(float(e['end_time']) - float(e.get('time') or 0.0), 1e-6) if e.get('speed_type') == 'Stretch' and 'end_time' in e else float(e.get('speed') or 1.0)
    shift = (np.asarray(own.get('translation') or [0.0, 0.0, 0.0], float) + [*by, 0.0]) * size
    if bone != '<root>':
        W = bone_at(bone, t)
        at = root(t) + shift @ W[:3, :3] + W[3, :3] * size
        return show.play(e['filename'], lambda x: (at, (0.0, 0.0, 0.0, 1.0)), t, thing.spans([e['animation']] if e.get('animation') else None), size * float(grow[0]), pace, ember=light)
    spans = thing.spans([e['animation']] if e.get('animation') else None, min((stop - t) * pace, long))
    show.play(e['filename'], lambda x: (root(x) + shift, (0.0, 0.0, 0.0, 1.0)), t, spans, size * float(grow[0]), pace, ember=light)


def stage(kit, game, plan, body, loop, scene, rules, seed=7):
    """Всё, что вылетает в петле: свои события анимаций (объекты эффектов и частицы на костях) и части ударов по правилу
    связки (effects.hits): {анимация: [{event, skill — снаряд, land — [умения на месте падения], pool — лужа} | {event, skill,
    mark: true — удар по земле} | {event, misc — имя строки MiscAnimated, light — вспышка
    на месте удара}]}; effects.recipe — каким рисованием (recipe_of); effects.packs — добавки к материалу тела между событиями;
    effects.glow — [{material, graph, part, why}]: какую долю своего света даёт материал или один его граф; effects.dark —
    [{bone, why}]: источники света босса, которых на записи боя нет; effects.unseen — [{file, why}]: всплески, которых там не видно;
    effects.shade — [{material, part, why}]: какая доля света съёмки достаётся слою; effects.bright — [{material, times, why}]: во сколько
    раз слой ярче; effects.raw — [{material, why}]: чьи картинки берутся как есть, без пересчёта из sRGB; effects.veil — [{material, rgb, why}]: дымка на слое, чёрном по файлам; effects.carried — [{object, by, light, why}]: на
    сколько ношеное боссом стоит на записи в стороне от места по файлу и чем светит; effects.dust — {times, why}: во сколько раз пыль места ярче обычной; effects.floor — {times, why}: во сколько раз ярче
    своё сияние лежащего на полу; effects.places — места ударов, снятые с записи боя (places_of); effects.ways — пути предметов
    (ways_of), а лучи — ray_of; effects.acts и effects.worn — true: эффекты из файла действий и то, что босс носит с появления (worn_of)."""
    import boss_clips as bc
    zone, own = zone_path(game, plan), rules.get('effects') or {}
    scene.recipe = kit.lib.recipe = recipe_of(own)
    show, size = Show(kit, seed), float(plan.get('size') or 1.0)
    show.fps, show.sockets = scene.fps, {}
    kit.lib.zone((zone and dust_of(kit.files, zone)) or (0.5, 0.5, 0.5), dust_times(own))
    carried = carried_of(kit.files, own)
    ao = plan['variety']['AOFiles'][0]
    skeleton = kit.reader.ao_info(ao)['skeleton']
    lengths = bc.lengths_of(kit.reader, skeleton, loop['seq'], body)
    frames = bc.frame_list(lengths, loop['seq'])
    fps = scene.fps
    seg = [(n / fps, clip) for n, (clip, t) in enumerate(frames) if t == 0.0]
    roots = scene.root * FLIP
    clock = np.arange(len(roots)) / fps
    root = lambda t: np.array([np.interp(t, clock, roots[:, c]) for c in range(3)])
    rnd = np.random.default_rng(seed)
    sockets = {}
    for text in bc.ao_chain(kit.files, ao):
        sockets.update(sockets_of(text))
    show.sockets = sockets
    acts, show.unseen = acts_of(plan['act_text']) if own.get('acts') else {}, unseen_of(kit.files, own)
    kit.lib.gain, kit.lib.shade, kit.lib.bright = glow_of(kit.files, own), shade_of(kit.files, own), bright_of(kit.files, own)
    kit.lib.matt, kit.lib.raw = matt_of(own), frozenset(raw_of(kit.files, own))
    kit.lib.over, kit.lib.above, kit.lib.away = floor_of(own), ABOVE if own.get('floor') else 0.0, away_of(kit.files, own)
    kit.lib.veil, kit.lib.dim = veil_of(kit.files, own), dim_of(kit.files, own)
    plays, parts = bc.plays_of(kit.files, plan['variety']), None
    real = groups_in(kit.files, body, own, plan['variety'])
    groups = dict(real, **groups_of(own, real, [b['name'] for b in kit.reader.skeleton(skeleton)['bones']]))

    def local(i):
        return scene.frames[i].astype(float) * FLIP - roots[i], roots[i]
    ends, spans, names = [s for s, _c in seg[1:]] + [len(frames) / fps], [], []
    back, _name, turn = bc.turn_of(kit.reader, skeleton, loop, lengths, body) if len(loop['seq']) > 1 else (None, None, 0)
    base_on = base_packs(kit.files, plan['variety'], own['worn']) if own.get('worn') not in (None, False, True) else []
    held = trailing_of(kit, kit.reader.ao_info(ao)['attach'] + bc.extras(plan, loop))

    def at_of(clip, base, shift, s0, f):
        """Кадр f отрезка: (скелет, время его ключей). Хвост цепочки к концу уже переходит в её начало."""
        late = f - (lengths[clip] + 1 - turn)
        if turn and s0 == seg[-1][0] and late >= 0:
            return back, bc.AFTER + min(late, turn - 1)
        return kit.reader.skeleton(skeleton, base), shift + min(f, lengths[clip])
    for (s0, clip), s1 in zip(seg, ends):
        if clip == bc.UNDER:
            continue
        base, shift, _end = body.span(clip)
        poses = {}
        names = [b['name'] for b in kit.reader.skeleton(skeleton, base)['bones']]

        def pose(t, base=base, shift=shift, s0=s0, clip=clip, poses=poses):
            k = round((min(max(t, s0), s0 + lengths[clip] / fps) - s0) * 60)
            if k not in poses:
                poses[k] = boss_model.world(*at_of(clip, base, shift, s0, k / 2.0))
            return poses[k]

        def bones(group, t, pose=pose, names=names):
            out = []
            for b in groups.get(group) or []:
                b, shift_ = (b, [0, 0, 0]) if b in names else sockets.get(b, (b, [0, 0, 0]))
                if b in names:
                    W = pose(t)[names.index(b)]
                    out.append(np.asarray(shift_) @ W[:3, :3] + W[3, :3])
            return np.array(out) if out else np.zeros((1, 3))

        def blade(group, t, base=base, shift=shift, s0=s0, clip=clip, names=names):
            """Кости группы в мире плавно, между кадрами анимации тоже: по ним идёт след."""
            with bc.smooth_keys():
                W = boss_model.world(*at_of(clip, base, shift, s0, max(t - s0, 0.0) * fps))
            out = []
            for b in groups.get(group) or []:
                b, shift_ = (b, [0, 0, 0]) if b in names else sockets.get(b, (b, [0, 0, 0]))
                if b in names:
                    M = W[names.index(b)]
                    out.append(np.asarray(shift_) @ M[:3, :3] + M[3, :3])
            return np.array(out) * size + root(t) if out else root(t)[None]
        mine, whole, zero = body.events(clip), body.events(base), s0 - shift / fps      # zero — начало анимации на часах петли
        spans.append((s0, s1, base, pose, zero))
        lines = {e['name']: (lambda now, c=line_of(e['curve']), a=zero + float(e['time']): c(now - a)) for e in whole if e.get('type') == 'TimelineParameterEventType'}
        long = whole_of(kit.reader, skeleton, base)
        lines[G.SHARE] = lambda now, zero=zero, long=long: min(max((now - zero) / long, 0.0), 1.0)
        packs = [(zero + float(e['time']), zero + float(e['end_time']) if 'end_time' in e else s1, e['filename']) for e in whole if e.get('type') == 'EffectPackEventType']
        for p in (own.get('packs') or {}).get(base) or []:            # включает и выключает событие анимации
            when = {e.get('name'): zero + float(e['time']) for e in whole if e.get('name') in (p['from'], p['to'])}
            packs.append((when[p['from']], when[p['to']], p['pack']))
        for h in halo_of(kit.files, own):
            for t0, t1, path in packs:
                if path == h['pack'] and min(t1, s1) > max(t0, s0):
                    show.lamps.append(L.Halo(lambda t, h=h, blade=blade: blade(h['group'], t).mean(0) + np.asarray(h['by'], float) * [1.0, 1.0, -1.0], h['rgb'], h['radius'], h['line'], t0, min(t1, s1)))
        for t0, t1, path in packs:                             # частицы, которые добавка рассыпает по группам костей тела
            for file, g in strewn_of(kit.files, path, real, seed) if min(t1, s1) > max(t0, s0) else ():
                if file.lower().endswith('.trl'):
                    show.ribbon(file, lambda x, g=g, blade=blade: blade(g, x), max(t0, s0), min(t1, s1), root)
                    continue
                show.pet(file, lambda x, g=g, bones=bones: X.Place(root(x), scale=(size,) * 3, bones=bones(g, x)), max(t0, s0), min(t1, s1), whole=t1 - t0)
                if kit.old(file):
                    show.old(file, lambda x, g=g, blade=blade: X.Place(root(x), bones=blade(g, x)), max(t0, s0), min(t1, s1) - max(t0, s0), size, t1 - t0)
            show.said += ['%.2f–%.2f по телу: %s' % (max(t0, s0), min(t1, s1), path.rsplit('/', 1)[-1])] if min(t1, s1) > max(t0, s0) and strewn_of(kit.files, path, real, seed) else []
        packs += [(0.0, s1 + 1.0, path) for path in base_on]
        packs = [(max(t0, s0), min(t1, s1), *more) for t0, t1, path in packs if min(t1, s1) > max(t0, s0) for more in packs_of(kit.files, path)]
        parts = parts if parts is not None else skins_on(kit, plan, body, loop, scene)
        skins = [(v, skin) for v, skin in ((v, D.Glow(kit.lib, mesh, mat, packs, seed, kit.lib.recipe > 1)) for v, mesh, mat in parts) if skin.ever()]
        for _v, skin in skins if any(over == D.ALONE for *_p, over in packs) else ():
            skin.under = kit.own(skin.path)
        if skins:
            show.glow(skins, local, s0, s1, lines)
        show.said += ['%.2f–%.2f тело%s: %s' % (t0, t1, ' поверх' if over else '', more.rsplit('/', 1)[-1]) for t0, t1, more, over in packs]
        for path, its in acts.get(base, []):
            show.actor(path, root, zero, its, s1, s0)
            show.said.append('%.2f %s — эффект действия' % (zero, path.rsplit('/', 1)[-1]))
        for e in mine:
            t, kind = s0 + float(e.get('time') or 0.0), e.get('type')
            if t >= s1:
                continue
            if e.get('bone_group') and e['bone_group'] not in groups and kind in ('ParticleEffectEventType', 'TrailsEffectEventType'):
                kit.lib.skipped[(ao, 'нет группы костей ' + e['bone_group'])] = 1
            for obj in plays.get((e.get('name'), base), []) + plays.get((e.get('name'), None), []) if e.get('name') else ():
                show.thing(obj, root(t), t)
                show.said.append('%.2f %s по событию %s' % (t, obj.rsplit('/', 1)[-1], e['name']))
            if kind == 'AnimatedObjectEventType' and kit.lib.recipe > 2 and ({'animation', 'height'} & set(e)):
                big = size if e.get('inherit_scale') else 1.0
                at = root(t) + np.append(np.asarray(e.get('offset') or [0, 0], float)[:2], -float(e.get('height') or 0.0)) * big
                show.play(e['ao_type'], lambda x, at=at: (at, (0.0, 0.0, 0.0, 1.0)), t, kit.thing(e['ao_type']).spans([e['animation']] if e.get('animation') else None), big)
                show.said.append('%.2f %s: %s' % (t, e['ao_type'].rsplit('/', 1)[-1], e.get('animation') or 'своя анимация'))
            elif kind == 'AnimatedObjectEventType':
                at = root(t) + np.append(np.asarray(e.get('offset') or [0, 0], float)[:2], 0.0)
                show.thing(e['ao_type'], at, t)
                show.said.append('%.2f %s' % (t, e['ao_type'].rsplit('/', 1)[-1]))
            elif kind == 'ParticleEffectEventType' and e['filename'] not in show.unseen:
                g = e.get('bone_group')
                stop = min(s0 + float(e['end_time']), s1) if 'end_time' in e else None
                show.pet(e['filename'], lambda x, g=g, bones=bones: X.Place(root(x), scale=(size,) * 3, bones=bones(g, x)), t, stop,
                         whole=float(e['end_time']) - float(e.get('time') or 0.0) if 'end_time' in e else None)
                if kit.old(e['filename']):
                    show.old(e['filename'], lambda x, g=g, blade=blade: X.Place(root(x), bones=blade(g, x)), t, (stop or s1) - t, size, stop and stop - t)
                show.said.append('%.2f %s на %s' % (t, e['filename'].rsplit('/', 1)[-1], g))
            elif kind == 'AttachedAnimatedObjectEventType':
                carry(show, e, root, t, min(s0 + float(e['end_time']), s1) if 'end_time' in e else s1, size, lambda b, x, pose=pose, names=names: pose(x)[names.index(b)],
                      **carried.get(e['filename'], {}))
                show.said.append('%.2f %s при боссе' % (t, e['filename'].rsplit('/', 1)[-1]))
            elif kind == 'TrailsEffectEventType' and plan.get('ribbons'):
                g = e.get('bone_group')
                show.ribbon(e['filename'], lambda x, g=g, blade=blade: blade(g, x), t, min(s0 + float(e['end_time']), s1) if 'end_time' in e else s1, root)
                show.said.append('%.2f след %s на %s' % (t, e['filename'].rsplit('/', 1)[-1], g))
        for what in shots_of(game, own, groups, base, clip):
            hits = moments_of(what, body.events(clip), base, s1 - s0)
            if 'rays' in what or 'ways' in what:
                stretch(show, what, hits, body.events(clip), root(s0), s0, blade)
                show.said.append('%s × %d: %s, %d' % (what['event'] or 'через %.2f с' % what['at'], len(hits), what['path'].rsplit('/', 1)[-1], len(what.get('rays') or what['ways'])))
                continue
            if 'places' in what:
                settle(show, what, hits, body.events(clip), root(s0), s0, size)
                show.said.append('%s × %d на местах %d: %s' % (what['event'] or 'через %.2f с' % what['at'], len(hits), len(what['places']), (what.get('path') or what['thing']['AOFiles'][0]).rsplit('/', 1)[-1]))
                continue
            row, land = what['thing'], what['land']
            show.said.append('%s × %d: %s → %s' % (what['skill'] or what['event'] or 'через %.2f с' % what['at'], len(hits), (row['AOFiles'][0].rsplit('/', 1)[-1] if row else 'удар'), [a.rsplit('/', 1)[-1] for a in land]))
            for e in hits:
                t = s0 + float(e['time'])
                here = np.asarray(e.get('position') or [0, 0, 0], float) * size
                if row is None:
                    for a in land:
                        if kit.lib.recipe > 2 and what['skill']:        # удар по площади смотрит от босса на свою точку: пять лучей расходятся веером
                            way = here * [1, 1, 0]
                            show.stay(a, root(t) + way, t, kit.thing(a).spans(), stand(math.degrees(math.atan2(way[0], -way[1]))) if np.linalg.norm(way) > 1 else stand())
                        else:
                            show.thing(a, root(t) + here * [1, 1, 0], t)
                    if 'light' in what:                         # вспышка раскалённого в точке удара: в игре её даёт общий свет
                        spot, light = root(t) + here * [1, 1, 0] - [0, 0, float(what['light'].get('up') or 0.0)], what['light']
                        show.lamps.append(lamp_of(light, lambda x, spot=spot: spot, t, t + light['line'][-1][0]))
                    continue
                p0 = root(t) + here
                speed, high, ahead = what['speed'], max(-p0[2], 1.0), what['ahead']
                if e.get('contact_ref'):                        # летит туда, куда смотрит пасть
                    way = here - np.asarray(e['contact_ref'], float) * size
                    k = high / max(way[2], 1e-3)
                    p1, T = p0 + way * k, float(np.linalg.norm(way) * k) / speed
                else:
                    way = here[:2] / max(np.linalg.norm(here[:2]), 1e-6)
                    turn, far = rnd.random() * 2 * math.pi, math.sqrt(rnd.random()) * what['spread']
                    aim = p0[:2] + way * FAR if ahead else root(t)[:2] + way * what['reach']
                    p1 = np.append(aim + far * np.array([math.cos(turn), math.sin(turn)]), 0.0)
                    T = FAR / speed
                    if ahead:                                   # мимо цели и прочь из кадра, ровно над землёй
                        way = p1 - p0
                        way = np.append(way[:2] / max(np.linalg.norm(way[:2]), 1e-6), 0.0)
                        show.shot(row, Flight(p0, p0 + way * AWAY, t, AWAY / speed, 0.0), (), False)
                        continue
                p1[2] = 0.0
                show.shot(row, Flight(p0, p1, t, T, what['gravity']), land)
                if what.get('pool'):
                    show.pool(what['pool']['object'], p1, t + T, what['pool']['size'], 'loop')
    show.lamps += lamps_on(kit, ao, spans, names, root, len(frames) / fps, dark_of(own), size, states_of(own), sockets)
    if held or base_on:
        constant(show, kit, real, held, base_on, worn_of(kit.files, plan['variety'], own['worn']) if base_on else (), size, seed,
                 round_of(scene, roots, seg, lambda s0, clip, t: (kit.reader.skeleton(skeleton, body.span(clip)[0]), at_of(clip, *body.span(clip)[:2], s0, max(t - s0, 0.0) * fps)), len(frames) / fps))
    for bone, obj in worn_of(kit.files, plan['variety']) if own.get('worn') is True else ():
        at = lambda t, i=names.index(bone): boss_model.world(kit.reader.skeleton(skeleton, spans[0][2]), t * fps)[i]
        if any(np.abs(at(t) - np.eye(4)).max() > STILL / 10 for t in np.linspace(0.0, spans[0][1], 5)):
            raise ValueError('объект %s на кости %s, которая движется, — такого ещё не было' % (obj, bone))
        show.wear(obj, lambda t: (root(t), (0.0, 0.0, 0.0, 1.0)), len(frames) / fps, size)
        show.said.append('всё время %s при боссе' % obj.rsplit('/', 1)[-1])
    return show


def round_of(scene, roots, seg, limb, long):
    """Где стоит босс в любой миг, если петля идёт по кругу: функция t → ({кость: номер}, мировые матрицы костей, место босса). До начала
    петли и после её конца — соседние круги: путь за круг у них свой. seg — [(начало, анимация)], limb(s0, clip, t) — (скелет, поза)."""
    import boss_clips as bc
    far = roots[-1] - roots[0] + (roots[-1] - roots[-2] if len(roots) > 1 and not scene.cut else 0.0)
    clock, way = np.append(np.arange(len(roots)) / scene.fps, long), np.concatenate([roots, [roots[0] + far]])
    seen, order = {}, {}

    def at(t):
        lap = math.floor(t / long + 1e-9)
        now = min(max(t - lap * long, 0.0), long)
        key = round(now * 960)
        if key not in seen:
            s0, clip = [s for s in seg if s[0] <= now + 1e-9][-1]
            if clip == bc.UNDER:
                seen[key] = None
            else:
                sk, pose = limb(s0, clip, now)
                with bc.smooth_keys():
                    seen[key] = boss_model.world(*pose)
                if not order:
                    order.update((b['name'], i) for i, b in enumerate(sk['bones']))
        return order, seen[key], np.array([np.interp(now, clock, way[:, c]) for c in range(3)]) + far * lap
    at.long = long
    return at


def constant(show, kit, groups, held, packs, worn, size, seed, where):
    """То, что держится на боссе весь бой: следы вещей (trailing_of), частицы и объекты эффект-паков packs. where — round_of: петля идёт
    по кругу, поэтому за вещью и в первом её кадре тянется конец прошлого круга, а рождённое в нём доживает своё."""
    def points(group, t):
        order, W, spot = where(t)
        out = []
        for b in groups.get(group) or [] if W is not None else ():
            if b in order:
                out.append(W[order[b]][3, :3] * size + spot)
            elif b in show.sockets and show.sockets[b][0] in order:
                bone, shift = show.sockets[b]
                M = W[order[bone]]
                out.append((np.asarray(shift) @ M[:3, :3] + M[3, :3]) * size + spot)
        return np.array(out) if out else spot[None]

    def edge(bone, spots, t):
        order, W, spot = where(t)
        return (spots @ W[order[bone]][:3, :3] + W[order[bone]][3, :3]) * size + spot
    n = len(show.items)
    for bone, spots, file in held:
        show.ribbon(file, lambda t, bone=bone, spots=spots: edge(bone, spots, t), -LAP, math.inf, lambda t: where(t)[2])
        show.said.append('всё время %s за %s' % (file.rsplit('/', 1)[-1], bone))
    for path in packs:
        its = strewn_of(kit.files, path, groups, seed)
        for file, g in its:
            show.pet(file, lambda t, g=g: X.Place(where(t)[2], scale=(size,) * 3, bones=(points(g, t) - where(t)[2]) / size), 0.0, where.long)
        show.said += ['всё время по телу %s × %d' % (path.rsplit('/', 1)[-1], len(its))] if its else []
    show.worn |= {id(what) for _kind, _start, what in show.items[n:]}
    for bone, obj in worn:
        def place(t, bone=bone):
            order, W, spot = where(t)
            M = W[order[bone]]
            return M[3, :3] * size + spot, tuple(G.quat_of(M[:3, :3] / np.maximum(np.linalg.norm(M[:3, :3], axis=1, keepdims=True), 1e-9)))
        show.wear(obj, place, where.long, size)
        show.said.append('всё время %s на %s' % (obj.rsplit('/', 1)[-1], bone))


LAP = 2.0                                       # столько секунд прошлого круга видит постоянный след: дольше ни один не живёт
FADE = 0.35                                     # за столько секунд до повторения удара прежний его след гаснет


class Shots:
    """Снимки испускателей петли по кадрам: каждый испускатель считается один раз. С папкой folder снимки лежат в ней (их
    считают одни процессы, а рисуют другие), без неё — в памяти."""

    def __init__(self, show, scene, folder=None):
        self.fps, self.limit, self.folder = scene.fps, scene.count + int(LEFT * scene.fps) + 2, folder
        self.sources, self.known, self.worn = show.sources(scene.fps), {}, (show.worn, 2 * scene.count)
        for e, _first in self.sources:                         # есть слои, что летят по осям экрана: камера нужна уже счёту
            e.camera = scene.camera(0)
        self.number = {id(e): n for n, (e, _first) in enumerate(self.sources)}

    def run(self, n):
        """Посчитать испускатель n: снимок на каждый кадр, начиная с его первого."""
        e, first = self.sources[n]
        rows = []
        for k in range(self.worn[1] if id(e) in self.worn[0] else self.limit):
            now = (first + k) / self.fps
            e.advance(now)
            rows.append(e.snapshot() if now >= e.start + BORN else None)
            if e.done:
                break
        while rows and rows[-1] is None:
            rows.pop()
        return rows

    def _path(self, n):
        return Path(self.folder) / ('%03d.bin' % n)

    def write(self, n):
        """Снимки испускателя n — в файл: рисованию нужен один кадр, а не весь ряд."""
        path = self._path(n)
        path.parent.mkdir(parents=True, exist_ok=True)
        marks, tmp = [], path.with_suffix('.tmp')
        with open(tmp, 'wb') as f:
            for row in self.run(n):
                marks.append(f.tell())
                pickle.dump(row, f, 5)
            end = f.tell()
            pickle.dump(marks, f, 5)
            f.write(struct.pack('<q', end))
        tmp.replace(path)

    def get(self, e, k):
        """Снимок испускателя e через k кадров после его начала; None — частиц нет."""
        n = self.number[id(e)]
        if n not in self.known:
            if self.folder is None:
                self.known[n] = self.run(n)
            else:
                with open(self._path(n), 'rb') as f:
                    f.seek(-8, 2)
                    f.seek(struct.unpack('<q', f.read(8))[0])
                    self.known[n] = pickle.load(f)
        rows = self.known[n]
        if not 0 <= k < len(rows):
            return None
        if self.folder is None:
            return rows[k]
        with open(self._path(n), 'rb') as f:
            f.seek(rows[k])
            return pickle.load(f)


def todo(show, scene, i, shots):
    """Что рисовать в кадре i. То, что пережило петлю, гаснет за LEFT секунд следующего круга: петля замыкается, а удар каждый
    раз начинается на чистом полу — видно, что оставил именно он (в игре лужи и комья лежат дольше).
    -> [(проходы, испускатель, снимок, угасание, с прошлого круга, место)]"""
    n, fps, out = scene.count, scene.fps, []
    for kind, start, what in show.items:
        first = show.frame(start, fps) if kind == 'всплеск' else int(math.ceil(start * fps - 1e-6))
        last = min(start, LEFT) + n / fps
        for j, back in ((i, False), (i + n, True)):
            now = j / fps
            fade, worn = min(1.0, max(0.0, (last - now) / FADE)), id(what) in show.worn
            if worn:                                            # то, что босс носит, рождается всё время, а рождённое в прошлом круге доживает своё
                if back and kind == 'след' and what[1].t1 == math.inf:
                    continue                                    # постоянный след и так идёт из прошлого круга
                fade = 1.0
            elif not first <= j < first + n or j > int(last * fps) or fade <= 0:
                continue
            if kind == 'след':
                t, flight = what
                if now - t.lasts <= flight.t1:
                    out.append(([t], None, {'t': now, 't0': flight.t0, 't1': flight.t1,
                                          'path': flight.seen(now) if isinstance(flight, Sweep) else flight.at}, fade, back, None))
            elif kind == 'сетка':
                skins, at_time = what
                snap = at_time(now)
                if snap is not None:
                    out.append((skins, None, snap, fade * snap['fade'], back, None))
            elif kind == 'тело':
                skins, local, end, lines = what
                if now < end - 1e-6 and not back:
                    pos, root = local(i)
                    snap = {'origin': root, 't': now, 'start': start, 'lines': {k: c(now) for k, c in lines.items()}}
                    out += [([skin], None, dict(snap, local=pos[part]), 1.0, False, None) for part, skin in skins]
            else:
                ems, at = (what[0].ems, what[1]) if kind == 'всплеск' else ([what], None)
                for e in ems:
                    snap = shots.get(e, j - first)
                    if snap is not None:
                        out.append((e.passes, e, snap, fade, back, at))
    return out


def draw(scene, i, todo, show):
    """Кадр i с эффектами: (Frame, исходная картинка)."""
    lamps = [x for x in (l.at(i / scene.fps) for l in show.lamps) if x]
    fr, img = scene.frame(i, show.kit.textures, lamps, show.kit.lib.soil)
    own = [(passes[0], snap) for passes, _em, snap, *_ in todo if passes[0].body]
    for passes, em, snap, fade, back, at in todo:
        if not passes[0].body:
            fr.add(passes, em, snap, fade, scene.camera(i, back, at, lamps) if back or at is not None else None)
    if own:
        fr.glow(own)
    fr.finish()
    return fr, img


# ---------- несколько процессов

class Job:
    """Связка для рабочего процесса: откуда читать игру и где лежат кадры тела (work: camera.json и папки петель). files —
    другие файлы игры (проверка пересборки): с ними рабочих процессов нет, всё считается здесь же. who — помощник из правила связки: его
    тело и эффекты вместо босса, его папка — work; rules тогда — правило этого помощника, whole — всей связки."""

    def __init__(self, name, pages, rules, work, dat, calc, game=None, oodle=None, files=None, who=None):
        import boss_clips as bc
        self.name, self.pages, self.whole, self.who, self.work = name, pages, rules, who, str(work)
        self.rules = bc.helper_rules(rules, who) if who else rules
        self.dat, self.calc, self.from_, self.oodle, self.files = str(dat), str(calc), game, oodle, files
        self.game = self.now = None

    def open(self):
        import boss_clips as bc
        import game_files
        files = self.files or game_files.Files(self.from_ or game_files.GAME, self.oodle or game_files.OODLE)
        self.game = bc.Game(files, self.dat, self.calc)
        self.plan = bc.plan_bundle(self.game, self.name, self.pages, self.whole)
        self.plan = self.plan['helpers'][self.who] if self.who else self.plan
        self.body, self.shared, self.decoded = bc.body_of(files, self.plan), {}, {}
        return self

    def stage(self, key, folder=True):
        """(Show, Scene, Shots) петли key; folder — снимки частиц лежат рядом с её кадрами. Прочитанное для петли — в rec."""
        import boss_clips as bc
        if self.game is None:
            self.open()
        if self.now is None or self.now[0] != key:
            home = Path(self.work) / key
            loop = next(x for x in self.plan['loops'] if x['key'] == key)
            camera = json.loads((Path(self.work) / 'camera.json').read_text(encoding='utf-8'))
            self.rec = bc.Recorder(self.game.files, self.shared)
            self.lost = {}                      # текстуры, которые не прочитались
            self.kit = Kit(self.rec, lambda s: self.lost.setdefault(s, 1), self.decoded)
            scene = Scene(home, camera, bc.background(), bc.LIGHT)
            show = stage(self.kit, self.game, self.plan, self.body, loop, scene, self.rules)
            self.now = key, (show, scene, Shots(show, scene, home / 'sim' if folder else None))
        return self.now[1]


JOB = []                                        # связка этого рабочего процесса


def _begin(job):
    if os.name == 'nt':                         # не мешать игре: ниже обычного
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
    JOB[:] = [job]


def _step(task):
    """Одно дело рабочего процесса -> (ответ, графы, которых не хватило, прочитанные файлы игры)."""
    what, key, n = task
    job, answer = JOB[0], None
    show, scene, shots = job.stage(key)
    if what == 'size':
        answer = len(shots.sources), scene.count, show.said
    elif what == 'count':
        shots.write(n)
    else:
        fr, img = draw(scene, n, todo(show, scene, n, shots), show)
        scene.save(fr, img, scene.folder / FRAMES / ('f%04d.png' % n))
    return answer, dict({'%s: %s' % k: v for k, v in job.kit.lib.skipped.items()}, **job.lost), dict(job.rec.read)


def stamp_of(job, key, plan):
    """Отпечаток готовых кадров: кадры тела, разбор петли и сам рисующий код."""
    import boss_clips as bc
    code = ''.join(meaning((Path(__file__).parent / n).read_text(encoding='utf-8')) for n in CODE)
    return bc.sha((code + bc.frames_stamp(Path(job.work) / key, Path(job.work) / 'camera.json') + str(plan)).encode())


def meaning(text):
    """Что код делает: разбор без пояснений и комментариев — их правка готовых кадров не касается."""
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)) and ast.get_docstring(node, clean=False) is not None:
            node.body = node.body[1:]
    return ast.dump(tree)


def paint(job, keys, workers=None, log=print, plans=None):
    """Кадры петель keys с эффектами — в папку FRAMES рядом с кадрами тела. plans — отпечатки разбора: с ними готовые кадры
    прежнего запуска не рисуются снова. -> {петля: {said, skipped — графы, которых не хватило, files — прочитанные файлы
    игры с отпечатками}}."""
    import boss_clips as bc
    out, left = {}, []
    for key in keys:
        note = Path(job.work) / key / 'fx.json'
        old = json.loads(note.read_text(encoding='utf-8')) if plans and note.is_file() else {}
        if old and old['stamp'] == stamp_of(job, key, plans[key]):
            out[key] = old
            log('  %s: effects already drawn' % key)
        else:
            left.append(key)
    if not left:
        return out
    pool = None
    if job.files is None:
        workers = workers or (WORKERS_GAME if bc.game_running() else WORKERS_FREE)
        pool = multiprocessing.get_context('spawn').Pool(workers, _begin, (job,))
    else:
        JOB[:] = [job]
    try:
        for key in left:
            home, t0 = Path(job.work) / key, time.time()
            for sub in ('sim', FRAMES):
                shutil.rmtree(home / sub, ignore_errors=True)
            (home / 'fx.json').unlink(missing_ok=True)
            (home / FRAMES).mkdir(parents=True)
            run = pool.imap_unordered if pool else map
            missing, files = {}, {}
            (ems, frames, said), skipped, read = next(iter(run(_step, [('size', key, 0)])))
            for part in ([('count', key, n) for n in range(ems)], [('draw', key, n) for n in range(frames)]):
                for _answer, skipped, read in run(_step, part):
                    missing.update(skipped)
                    files.update(read)
            shutil.rmtree(home / 'sim', ignore_errors=True)
            out[key] = {'stamp': stamp_of(job, key, (plans or {}).get(key)), 'said': said, 'skipped': missing, 'files': dict(sorted(files.items()))}
            (home / 'fx.json').write_text(json.dumps(out[key], ensure_ascii=False, indent=1), encoding='utf-8')
            log('  %s: %d effects on %d frames in %.0f s; graphs left out: %d' % (key, ems, frames, time.time() - t0, len(missing)))
    finally:
        if pool:
            pool.terminate()
            pool.join()
    return out
