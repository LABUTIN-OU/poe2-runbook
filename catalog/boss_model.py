# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Модель монстра из файлов установленной игры -> части в позе стойки (сетка + цветная текстура) для снимка
(catalog/boss_pics.py). Только чтение; разбор форматов — проба work/bestiary/boss-preview-probe (README там же).

.ao (текст): extends, AttachedAnimatedObject { attached_object = "<кость> <объект>" } (кость <root> — корень родителя),
     client { ClientAnimationController { skeleton } SkinMesh { skin } }, у неподвижных — fixed_mesh. Строки под skin в
     SkinMesh: «<часть>Shape = "<x>.mat:0"» — материал части, hide_segments = "<часть>,<часть>" — части этой сетки,
     которые игра прячет (колокол вороны в боевой стойке: в руки его вешает другая вещь).
.sm (текст): SkinnedMeshData, Materials (материал + число частей подряд), BoundingBox (min xyz, max xyz).
.smd версии 3: блок DOLm = u16 ver, u8 уровней детализации, u16 частей, u32 формат, на каждый уровень u32
     треугольников и u32 вершин; частей × (u32 начало, u32 число) в индексах; индексы u16 / u32; вершины (берётся первый
     уровень). Вершина: позиция f32×3, дальше по битам формата: 0x08 нормаль i8×4, 0x10 касательная i8×4, 0x20
     развёртка f16×2, 0x04 кости u8×4 + веса u8×4; 0x200 байтов не добавляет; 0x01 / 0x02 / 0x40 — по 4 байта после
     весов. Версии 1 и 2 (старые предметы) — свой заголовок, вершина 32 байта; у версии 2 перед частями ещё одно u32.
     Хвост после сетки — физика (physics_of): u32×8 (вид 4, 0, шаров, пар, 0, точек ткани, номеров, закреплённых); шар =
     f32×3 центр, f32 радиус, u32 кость, u32 длина имени, имя UTF-16; пара шаров — капсула; точка ткани = f32×3, u32×4 кости,
     f32×4 веса; номера точек треугольников и закреплённые — u32. У версии 3 перед хвостом имена частей.
.fmt версии 9: заголовок + DOLm (вершина без костей), после вершин — имена частей и пути материалов в UTF-16; версии 7
     и 8 (старое оружие) — без DOLm: fmt_old.
.ast (версии 7, 9, 11, 12): u8 версия, u8 костей, u8 ?, u8 анимаций, u32 0; кость = u8 брат, u8 сын, f32[16]
     (строчная матрица, перенос в 4-й строке, локально к родителю), u8 длина имени, u8 флаги (нет в версии 7), имя;
     анимации версий 7 и 9 (старые навесные вещи) не разобраны — у них поза сборки; записи света (версии 11+, их число
     — байт 7 заголовка); каталог анимаций; данные всех анимаций — один сжатый блок (Oodle). Дорожка: u8 флаг, u32
     кость, u32 масштабов, u32 поворотов, u32 смещений, u32×4, затем ключи (t, xyz), (t, xyzw), (t, xyz).
.mat (JSON): цвет — параметр графа Albedo… или файл *_colour* / *_clr* в textures, нет их — параметр с «colour» в
     имени (ColourSpecular_TEX графа 2ptSpecGloss: оружие Палача, юбка мельника; там две картинки рядом, цвет — левая
     половина: узел SampleTextureAtlas2); альфа режет дырки только у графа ForceAlphaTest…, и то
     если граф поверхности берёт непрозрачность из неё, а не ставит сам (…SpecMaskOpaque…: там альфа — блеск);
     слой ForceAddablend — наложенное свечение, не рисуется.
Матрицы — строчные (DirectX): v' = v · M, перенос в строке 3. Ось z игры растёт вниз (земля — 0).
Навесная вещь с attachment_bones (браслеты, юбки, полы) своих анимаций в бою не играет: эти её кости встают по
одноимённым костям тела (имена — без aux_ / phys_ и _jntBnd), остальные — как в позе сборки относительно них.
Вещь с attachment_groups (плащ Медведя, полы Олрота) — то же через группы костей (bone_group): кости группы тела и группы
вещи стоят парами по порядку. Тянет ли её физика к своей анимации, говорит animation_force_factor (pulled): тянет — остальные
кости по анимации; нет — ткань падает под своей тяжестью и ложится на капсулы тела (settle, fall)."""
import json
import math
import re
import struct

import numpy as np


class Refused(Exception):
    """Модель не собрать честно — картинки у босса не будет; текст — причина для отчёта."""


PLAIN = 0.042                    # блеск всего, что не железо: 4 % света (с ошибкой сжатия картинки), его даёт сама съёмка


def colour_of(im, tex, parts):
    """Цветная картинка частей parts из файла tex. У двойной (Reader.halved) цвет — левая половина, а блеск сверх обычного
    — из правой: у железа своего цвета нет, видно только то, что оно отражает. Вещь вся чёрная (гильотина Палача) — её
    вид целиком в блеске."""
    from PIL import Image
    if not any(p['texture'] == tex and p.get('half') for p in parts):
        return im
    a = np.asarray(im.convert('RGBA'), dtype=np.float32) / 255
    wide = a.shape[1] // 2
    skin, shine = (np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4) for x in (a[:, :wide, :3], a[:, wide:2 * wide, :3]))
    c = np.minimum(skin + (shine if np.median(skin.max(2)) < np.median(shine.max(2)) / 4 else np.maximum(shine - PLAIN, 0)), 1)
    c = np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)
    return Image.fromarray((np.concatenate([c, a[:, :wide, 3:]], 2) * 255 + 0.5).astype(np.uint8))


# ---------- скелет и анимации (.ast)

def ast_bones(d):
    """Кости .ast: {ver, nanim, bones: [{i, sib, child, m (4×4), name}], end — где кончились кости}."""
    ver, nb, n2, nanim = d[0], d[1], d[2], d[3]
    off = 8
    out = []
    for i in range(nb):
        sib, child = d[off], d[off + 1]
        m = np.array(struct.unpack_from('<16f', d, off + 2), dtype=np.float64).reshape(4, 4)
        ln = d[off + 66]
        head = 68 if ver >= 9 else 67       # версии 9, 11, 12: байт флагов перед именем (у 7 его нет)
        name = d[off + head:off + head + ln].decode('ascii', 'replace')
        out.append({'i': i, 'sib': sib, 'child': child, 'm': m, 'name': name})
        off += head + ln
    return {'ver': ver, 'n2': n2, 'nanim': nanim, 'bones': out, 'end': off}


def ast_parents(bl):
    """Родитель каждой кости (-1 у корня) — по ссылкам «сын» / «брат» (0xFF — нет)."""
    par = [-1] * len(bl)
    stack = [(0, -1)] if bl else []
    seen = set()
    while stack:
        i, p = stack.pop()
        while i != 0xFF and i < len(bl) and i not in seen:
            seen.add(i)
            par[i] = p
            stack.append((bl[i]['child'], i))
            i = bl[i]['sib']
    return par


def ast_directory(d, old=False):
    """(кости, каталог анимаций [{name, base, tracks, fps, flags, off, size}], где начинается сжатый блок данных).
    old — разобрать и анимации версий 9 и 10 (заголовок короче на два и на один байт): картинки боссов сняты без них."""
    r = ast_bones(d)
    off = r['end']
    for _ in range(d[7] if r['ver'] >= 10 else 0):        # записи света: u16 длина имени, ещё 58 байт, имя
        (ln,) = struct.unpack_from('<H', d, off)
        off += 60 + ln
    out = []
    if r['ver'] < (9 if old and not (r['ver'] == 9 and d[7]) else 11):      # анимации версии 7 не разобраны: только поза сборки
        return r, out, off
    for _ in range(r['nanim'] if r['ver'] < 11 else 0):
        head = r['ver'] - 4
        tracks, _z, fps, flags = d[off:off + 4]
        doff, dsz = struct.unpack_from('<II', d, off + head)
        name = d[off + head + 8:off + head + 8 + d[off + head - 1]].decode('ascii')
        out.append({'name': name, 'base': '', 'tracks': tracks, 'fps': fps, 'flags': flags, 'off': doff, 'size': dsz})
        off += head + 8 + len(name)
    for _ in range(r['nanim'] if r['ver'] >= 11 else 0):
        tracks, _z, fps, flags, has_base, ln, bln = d[off:off + 7]
        doff, dsz = struct.unpack_from('<II', d, off + 7)
        name = d[off + 15:off + 15 + ln].decode('ascii')
        base = d[off + 15 + ln:off + 15 + ln + bln].decode('ascii') if has_base else ''
        out.append({'name': name, 'base': base, 'tracks': tracks, 'fps': fps, 'flags': flags, 'off': doff, 'size': dsz})
        off += 15 + ln + (bln if has_base else 0)
    return r, out, off


def ast_tracks(blob, nbones, numbers=8, tints=None):
    """Дорожки одной анимации: {кость: (масштабы, повороты, смещения)} — ключи numpy (t, значения). numbers — сколько
    чисел в заголовке дорожки: в версии 9 — семь. В tints (словарь) складывает четвёртую дорожку костей, у кого она есть:
    (t, сдвиг рисунка u и v, непрозрачность) — так объекты эффектов проявляются и гаснут (boss_fx.Thing.tint)."""
    off, out = 0, {}
    while off < len(blob):
        flag = blob[off]
        c = struct.unpack_from('<%dI' % numbers, blob, off + 1)
        bone = c[0]
        off += 1 + 4 * numbers
        if flag:
            # запись с флагом после дорожек костей (видели в конце стойки Титана): дальше не кости — стоп
            if len(out) >= nbones * 0.9:
                return out
            raise ValueError('track of bone %d: flag %d at %d' % (bone, flag, off - 33))
        ns, nr, npos = c[1], c[2], c[3]
        if c[4] or c[5]:
            raise ValueError('track of bone %d: key kinds 4/5 not read yet %s' % (bone, c))
        sc = np.frombuffer(blob, '<f4', ns * 4, off).reshape(ns, 4) if ns else None
        off += 16 * ns
        ro = np.frombuffer(blob, '<f4', nr * 5, off).reshape(nr, 5) if nr else None
        off += 20 * nr
        po = np.frombuffer(blob, '<f4', npos * 4, off).reshape(npos, 4) if npos else None
        off += 16 * npos
        if tints is not None and c[6]:
            tints[bone] = np.frombuffer(blob, '<f4', c[6] * 4, off).reshape(c[6], 4)
        off += 16 * c[6]
        if bone >= nbones:
            raise ValueError('bone %d out of %d' % (bone, nbones))
        out[bone] = (sc, ro, po)
    if off != len(blob):
        raise ValueError('animation read to %d of %d bytes' % (off, len(blob)))
    return out


def quat_matrix(q):
    """Строчная матрица поворота единичного кватерниона (x, y, z, w)."""
    x, y, z, w = q / np.linalg.norm(q)
    m = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    return m.T


def sample(keys, t, n):
    """Значение ключа в момент t (ступенькой: последний ключ не позже t)."""
    if keys is None:
        return None
    ts = keys[:, 0]
    i = int(np.searchsorted(ts, t, side='right') - 1)
    i = max(0, min(i, len(ts) - 1))
    return keys[i, 1:1 + n].astype(np.float64)


def depth(par, i):
    n = 0
    while par[i] >= 0:
        i = par[i]
        n += 1
    return n


def local(bone, tr, t):
    """Матрица кости относительно родителя в момент t: ключи дорожки, нет их — поза сборки."""
    L = bone['m'].copy()
    if not tr:
        return L
    sc, ro, po = tr
    s, q, p = sample(sc, t, 3), sample(ro, t, 4), sample(po, t, 3)
    if q is None and p is None and s is None:
        return L
    R = L[:3, :3].copy() if q is None else quat_matrix(q)
    if q is None and s is not None:
        R = R / np.linalg.norm(R, axis=1, keepdims=True)
    S = np.diag(s) if s is not None else np.eye(3)
    L = np.eye(4)
    L[:3, :3] = S @ R
    L[3, :3] = p if p is not None else bone['m'][3, :3]
    return L


def world(sk, t=None, fixed=None):
    """Мировые матрицы костей: поза сборки (t None) или поза анимации в момент t (кадры). У скелета с добавочным слоем
    (sk['add'] — дорожки анимации append_anim строки стойки) матрица кости — слой поверх стойки: L = L_слоя · L_стойки.
    fixed — {номер кости: мировая матрица}: кости навесной вещи, которые берут позу одноимённых костей тела
    (attachment_bones); их потомки строятся от них."""
    bl, par = sk['bones'], sk['parents']
    add = sk.get('add') if t is not None else None
    W = [None] * len(bl)
    for i in sorted(range(len(bl)), key=lambda j: depth(par, j)):
        if fixed and i in fixed:
            W[i] = fixed[i]
            continue
        tr = sk['tracks'].get(i) if (t is not None and sk['tracks']) else None
        L = local(bl[i], tr, t)
        if add and add.get(i):
            L = local({'m': np.eye(4)}, add[i], t) @ L
        W[i] = L if par[i] < 0 else L @ W[par[i]]
    return W


def skin(pos, bones, weights, bind_w, pose_w):
    """Линейное смешение костей (строчные векторы)."""
    K = np.stack([np.linalg.inv(b) @ p for b, p in zip(bind_w, pose_w)])
    v = np.concatenate([pos, np.ones((len(pos), 1))], 1)
    out = np.zeros_like(v)
    w = weights / np.maximum(weights.sum(1, keepdims=True), 1e-9)
    for k in range(bones.shape[1]):
        out += w[:, k:k + 1] * np.einsum('ni,nij->nj', v, K[bones[:, k]])
    return out[:, :3]


# ---------- сетка (.smd, .fmt)

# части вершины по битам формата DOLm: 0x08 нормаль, 0x10 касательная, 0x20 развёртка, 0x04 кости и веса; 0x200 байтов
# не добавляет; 0x01 / 0x02 / 0x40 — по 4 байта после весов (проверено на 0x7d, 0x23e, 0x27c, 0x27e)
BITS = [(0x08, 'normal', 4), (0x10, 'tangent', 4), (0x20, 'uv', 4), (0x04, 'bones', 4), (0x04, 'weights', 4),
        (0x200, '', 0), (0x01, 'extra01', 4), (0x02, 'extra02', 4), (0x40, 'extra40', 4)]
KNOWN = 0
for _b, _n, _s in BITS:
    KNOWN |= _b


OLD_VERTEX = 0x23C           # вершина .smd версии 1: позиция, нормаль, касательная, развёртка, кости, веса — 32 байта


def layout(fmt):
    """Смещения частей вершины и её размер по формату DOLm."""
    if fmt & ~KNOWN:
        raise ValueError('vertex format 0x%x has parts not read yet' % fmt)
    lay, stride = {}, 12
    for bit, name, size in BITS:
        if fmt & bit and name:
            lay[name] = stride
            stride += size
    return lay, stride


def hang(sk, m, W_bind, W_pose, parent_world, cone):
    """Цепочки физических костей (phys_…) навесной вещи висят: игра роняет их силой тяжести, а в позе сборки они торчат
    вдоль руки (цепи Стенора). Каждая кость от начала цепочки к концу поворачивается к отвесу, но не дальше, чем на
    cone радиан от места, где её ставит предыдущая (enclosure_angle вещи). m — сетка: у концевой кости направление — к её
    точкам. -> мировые матрицы костей (в том же пространстве, что W_pose)."""
    up = parent_world if parent_world is not None else np.eye(4)
    was = [w @ up for w in W_pose]
    now, parents, bones = list(was), sk['parents'], sk['bones']
    kids = {}
    for i, p in enumerate(parents):
        kids.setdefault(p, []).append(i)
    main = m['bones'][np.arange(len(m['bones'])), m['weights'].argmax(1)]
    for i in range(len(bones)):
        p = parents[i]
        if p >= 0:
            now[i] = was[i] @ np.linalg.inv(was[p]) @ now[p]
        if not bones[i]['name'].startswith('phys_'):
            continue
        at = now[i][3, :3]
        if kids.get(i):
            tail = np.mean([was[k][3, :3] for k in kids[i]], 0)
        else:
            pts = m['pos'][main == i]
            if not len(pts):
                continue
            tail = (np.append(pts.mean(0), 1.0) @ np.linalg.inv(W_bind[i]) @ was[i])[:3]
        way = (np.append(tail, 1.0) @ np.linalg.inv(was[i]) @ now[i])[:3] - at
        size = np.linalg.norm(way)
        if size < 1e-3:
            continue
        way = way / size
        turn = min(math.acos(min(max(float(way[2]), -1.0), 1.0)), cone)       # отвес — ось z игры (вниз)
        axis = np.cross(way, [0.0, 0.0, 1.0])
        n = np.linalg.norm(axis)
        if n < 1e-6 or turn < 1e-3:
            continue
        k = axis / n
        K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
        R = np.eye(4)
        R[:3, :3] = (np.eye(3) + math.sin(turn) * K + (1 - math.cos(turn)) * K @ K).T        # векторы — строками
        there, back = np.eye(4), np.eye(4)
        there[3, :3], back[3, :3] = -at, at
        now[i] = now[i] @ there @ R @ back
    out = np.linalg.inv(up)
    return [w @ out for w in now]


def buffers(data, off, tris, verts, ranges, fmt, box, path):
    n = tris * 3
    if verts > 0xFFFF:
        idx = np.frombuffer(data, '<u4', n, off).astype(np.int64)
        off += 4 * n
    else:
        idx = np.frombuffer(data, '<u2', n, off).astype(np.int64)
        off += 2 * n
    lay, stride = layout(fmt)
    vb = np.frombuffer(data, np.uint8, verts * stride, off).reshape(verts, stride)
    pos = vb[:, 0:12].copy().view('<f4').reshape(verts, 3).astype(np.float64)
    if box is not None:
        lo, hi = np.array(box[:3]), np.array(box[3:])
        bad = ((pos < lo - 1) | (pos > hi + 1)).any(1).mean()
        if bad > 0.01:
            raise ValueError('%s: %.0f%% of vertices outside the box — vertex layout differs' % (path, bad * 100))
    o = lay.get('uv')
    uv = vb[:, o:o + 4].copy().view('<f2').reshape(verts, 2).astype(np.float64) if o else np.zeros((verts, 2))
    o = lay.get('bones')
    bones = vb[:, o:o + 4].astype(np.int64) if o else np.zeros((verts, 4), np.int64)
    o = lay.get('weights')
    weights = vb[:, o:o + 4].astype(np.float64) if o else np.zeros((verts, 4))
    return {'pos': pos, 'uv': uv, 'tri': idx.reshape(-1, 3), 'ranges': ranges, 'bones': bones, 'weights': weights,
            'skinned': 'bones' in lay, 'end': off + verts * stride}


def geometry(data, at, box, path):
    """Блок DOLm, начинающийся в at -> сетка (первый, самый подробный уровень детализации). Заголовок: u16 ver, u8 уровней,
    u16 частей, u32 формат, затем на каждый уровень u32 треугольников и u32 вершин (у сеток с двумя уровнями — две
    пары), затем части и данные первого уровня."""
    off = at + 4
    (_ver, lods, shapes, fmt) = struct.unpack_from('<HBHI', data, off)
    off += 9
    tris, verts = struct.unpack_from('<II', data, off)
    off += 8 * max(1, lods)
    ranges = [struct.unpack_from('<II', data, off + 8 * i) for i in range(shapes)]
    off += 8 * shapes
    return buffers(data, off, tris, verts, ranges, fmt, box, path)


def shape_names(data, shapes, start=0):
    """Имена частей сетки .smd версии 3: после вершин (и других уровней детализации) — длины имён (u32, байты UTF-16)
    и сами имена подряд («headShape», «spineShape»…), за ними — ещё таблица; по именам .ao подменяет материал части и
    прячет её. Таблица ищется с конца файла: допустимые длины, имена — слова из латиницы (бывают с «|»: «R_shoulderpad|
    shoulderpad|shoulderpadShape» у Дориани). Не нашлась — []."""
    if not shapes:
        return []
    last = len(data) - 4 * shapes
    for o in range(last - 2, max(start - 1, last - (1 << 20)), -1):
        lens = struct.unpack_from('<%dI' % shapes, data, o)
        if any(n % 2 or not 2 <= n <= 512 for n in lens) or o + 4 * shapes + sum(lens) > len(data):
            continue
        try:
            text = data[o + 4 * shapes:o + 4 * shapes + sum(lens)].decode('utf-16-le')
        except UnicodeDecodeError:
            continue
        names, k = [], 0
        for n in lens:
            names.append(text[k:k + n // 2])
            k += n // 2
        if all(re.fullmatch(r'[A-Za-z0-9_.|\-]+', x) for x in names):
            return names
    return []


def smd(data, path='', box=None):
    """Сетка с костями (.smd версий 3, 2 и 1) и имена её частей (names): у старых версий они стоят перед самой сеткой, а у
    версии 2 перед записями частей есть ещё одно число (юбка Олрота)."""
    at = data.find(b'DOLm')
    if data[0] == 3 and at >= 0:
        m = geometry(data, at, box, path)
        m['names'] = shape_names(data, len(m['ranges']), m['end'])
        return m
    if data[0] in (1, 2):
        (tris, verts, _u, shapes, slen) = struct.unpack_from('<IIBHI', data, 1)
        off = 16 + 24 + (4 if data[0] == 2 else 0)
        lens, starts = zip(*(struct.unpack_from('<II', data, off + 8 * i) for i in range(shapes))) if shapes else ((), ())
        off += 8 * shapes
        names, k = [], off
        for n in lens:
            names.append(data[k:k + n].decode('utf-16-le', 'replace'))
            k += n
        off += slen
        ends = [*starts[1:], tris]
        ranges = [(3 * s, 3 * (e - s)) for s, e in zip(starts, ends)]
        return dict(buffers(data, off, tris, verts, ranges, OLD_VERTEX, box, path), names=names)
    raise ValueError('unknown .smd version %d in %s' % (data[0], path))


def fmt_old(data, path=''):
    """Старая неподвижная сетка (.fmt версий 7 и 8: старое оружие — серп Бейры, пушка Хартлина): u8 версия, u32
    треугольников, u32 вершин, u16 частей, u32, рамка f32×6 (мин и макс по каждой оси), записи частей и точек (длина у
    версий разная), индексы u16, вершины по 24 байта (позиция, нормаль, касательная, развёртка f16×2 — с 20-го байта),
    имена и материалы (UTF-16). Начало индексов ищется: все индексы — номера вершин, вырожденных треугольников нет, вершины
    сразу за ними лежат в рамке, развёртка — обычные числа. Несколько частей — _fmt_old_parts."""
    tris, verts, shapes = struct.unpack_from('<IIH', data, 1)
    box = struct.unpack_from('<6f', data, 15)
    lo, hi = np.array(box[0::2]), np.array(box[1::2])
    size = 4 if verts > 0xFFFF else 2
    with np.errstate(all='ignore'):          # на чужих смещениях числа — мусор: так и узнаётся, что смещение не то
        if shapes != 1:
            return _fmt_old_parts(data, path, tris, verts, shapes, lo, hi, size)
        for start in range(39, 39 + 512):
            m = _fmt_old_at(data, start, tris, verts, lo, hi, size)
            if m:
                return m
    raise ValueError('%s: old fixed mesh version %d: layout not found' % (path, data[0]))


def _fmt_old_at(data, start, tris, verts, lo, hi, size):
    """Сетка, если её индексы начинаются с байта start; None — не с него."""
    end = start + tris * 3 * size + verts * 24
    if end > len(data):
        return None
    idx = np.frombuffer(data, '<u4' if size == 4 else '<u2', tris * 3, start).astype(np.int64)
    tri = idx.reshape(-1, 3)
    flat = ((tri[:, 0] == tri[:, 1]) | (tri[:, 1] == tri[:, 2]) | (tri[:, 0] == tri[:, 2])).mean()
    if idx.max() >= verts or len(np.unique(idx)) < verts * 0.9 or flat > 0.01:
        return None
    vb = np.frombuffer(data, np.uint8, verts * 24, start + tris * 3 * size).reshape(verts, 24)
    pos = vb[:, 0:12].copy().view('<f4').reshape(verts, 3).astype(np.float64)
    uv = vb[:, 20:24].copy().view('<f2').reshape(verts, 2).astype(np.float64)
    if ((pos < lo - 1) | (pos > hi + 1)).any() or not np.isfinite(uv).all() or np.abs(uv).max() > 64:
        return None
    tail = data[end:].decode('utf-16-le', 'replace')
    told = tail[2:] if len(tail) > 2 and struct.unpack_from('<I', data, end)[0] == len(tail) - 2 else ''      # сколько букв, имя части, материал
    return {'pos': pos, 'uv': uv, 'tri': idx.reshape(-1, 3), 'ranges': [(0, tris * 3)],
            'bones': np.zeros((verts, 4), np.int64), 'weights': np.zeros((verts, 4)), 'skinned': False, 'end': end,
            'names': [told.split('\0')[0]] if told else None, 'mats': re.findall(r'[A-Za-z0-9_ /.\-]+\.mat', tail)}


def _fmt_old_parts(data, path, tris, verts, shapes, lo, hi, size):
    """Та же сетка из нескольких частей (лучи Бейры). Записи частей — сразу за рамкой, по три числа: где в хвосте имя, где материал,
    с какого треугольника часть начинается; за ними без промежутка — индексы. Так у версий 4–7; у версии 8 записи длиннее — отказ."""
    rows = [struct.unpack_from('<III', data, 39 + 12 * k) for k in range(shapes)] if 39 + 12 * shapes <= len(data) else []
    starts = [r[2] for r in rows]
    m = _fmt_old_at(data, 39 + 12 * shapes, tris, verts, lo, hi, size) if starts and starts[0] == 0 and all(a < b for a, b in zip(starts, [*starts[1:], tris])) else None
    if not m or not m['names']:
        raise ValueError('%s: old fixed mesh version %d of %d parts not read yet' % (path, data[0], shapes))
    text = data[m['end'] + 4:].decode('utf-16-le', 'replace')
    name, mat = ([text[r[k]:].split('\0')[0] for r in rows] for k in (0, 1))
    return dict(m, ranges=[(3 * a, 3 * (b - a)) for a, b in zip(starts, [*starts[1:], tris])], names=name, mats=mat)


def fmt_mesh(data, path=''):
    """Неподвижная сетка: .fmt версии 9 — DOLm, после вершин — имена частей и пути материалов (UTF-16); версии 7 и 8 —
    fmt_old."""
    at = data.find(b'DOLm')
    if at < 0:
        if data[0] in (7, 8):
            return fmt_old(data, path)
        raise ValueError('%s: fixed mesh version %d not read yet' % (path, data[0]))
    m = geometry(data, at, None, path)
    told = fmt_tail(data) if data[0] == 9 else None
    if told and len(told[0]) == len(m['ranges']):
        m['names'], m['mats'] = [n for n, _mat in told[0]], [mat for _n, mat in told[0]]
    else:
        tail = data[m['end']:].decode('utf-16-le', 'replace')
        m['mats'] = re.findall(r'[A-Za-z0-9_ /.\-]+\.mat', tail)
    return m


def fmt_tail(data):
    """Хвост неподвижной сетки версии 9: ([(имя части, её материал)], {группа: точки (n, 3)}) — строки кончаются вместе с файлом, перед ними —
    сколько в них букв, точки групп, сами группы (у косы — handle и blade, по лезвию идёт её след) и части. Не разобрался — None."""
    parts, groups, points = struct.unpack_from('<HBH', data, 1)
    for n in range(1, min(len(data) // 2, 1 << 16)):
        at = len(data) - 4 - 2 * n
        spots = at - 12 * points
        head = spots - 6 * groups - 8 * parts
        if head < 0:
            break
        if struct.unpack_from('<I', data, at)[0] != n:
            continue
        text = data[at + 4:].decode('utf-16-le', 'replace')
        rows = [struct.unpack_from('<II', data, head + 8 * k) for k in range(parts)]
        sets = [struct.unpack_from('<BBI', data, spots - 6 * (groups - k)) for k in range(groups)]
        starts = [o for r in rows for o in r] + [o for _f, _c, o in sets]
        if len(text) != n or text[-1] != '\0' or sum(c for _f, c, _o in sets) != points or any(o >= n or o and '\0' not in text[o - 1:o + 1] for o in starts):
            continue
        word = lambda o: text[o:text.index('\0', o)]
        xyz, own = np.frombuffer(data, '<f4', 3 * points, spots).reshape(-1, 3).astype(float), {}
        for _f, c, o in sets:
            own[word(o)], xyz = xyz[:c], xyz[c:]
        return [(word(a), word(b)) for a, b in rows], own
    return None


def fmt_groups(data, path=''):
    """Группы точек неподвижной сетки: {имя: точки (n, 3)}; групп нет или версия другая — {}."""
    if data[0] != 9 or not data[3]:
        return {}
    tail = fmt_tail(data)
    if tail is None:
        raise ValueError('%s: группы точек не нашлись' % path)
    return tail[1]


# ---------- текстовые файлы и сборка

COLOUR = re.compile(r'(_clr|colour|color|diffuse|albedo|_c_|_c\.|_basecolou?r)', re.I)


def transform(pos, W):
    return (np.concatenate([pos, np.ones((len(pos), 1))], 1) @ W)[:, :3]


def moved(translation=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0)):
    """Как вещь стоит на кости, которая её несёт: матрица 4×4 (точка — строка), None — прямо на ней. Сначала размер, потом поворот
    [вокруг y, вокруг x, вокруг z] в радианах (сначала вокруг z, потом x, потом y), потом сдвиг в осях кости. Шип Бейры смоделирован стоя, а
    кость под ним лежит: без его «0 -1.571 0» и сдвига на 269,6 он торчал бы вбок и в воздухе."""
    out = np.diag([*(float(x) for x in scale), 1.0])
    for (i, k), by in zip(((0, 1), (1, 2), (2, 0)), (rotation[2], rotation[1], rotation[0])):
        turn = np.eye(4)
        turn[i, i] = turn[k, k] = np.cos(by)
        turn[i, k], turn[k, i] = np.sin(by), -np.sin(by)
        out = out @ turn
    out[3, :3] = translation
    return None if np.abs(out - np.eye(4)).max() < 1e-6 else out


class Reader:
    """Модель монстра из файлов игры (files — game_files.Files или такой же объект с get / text)."""

    def __init__(self, files, log=None):
        self.files = files
        self.log = log or (lambda text: None)
        self.notes = []          # что при сборке пропущено (для отчёта и правил)
        self.subs = {}           # держимая вещь (.ao строчными) -> её анимация в стойке (файл действий, subanim)
        self.append = None       # добавочный слой стойки тела (append_anim строки Idle)
        # части, которые сценарий монстра (.ot) где-то показывает (script_shows): их .ao прячет лишь до этого
        self.shows = {'all': False, 'names': set(), 'subs': set()}
        self.opacity = {}        # граф материала -> его связи и узлы: откуда он берёт непрозрачность (opacity_of)
        self.pairs = {}          # граф материала -> его параметры, где в одном файле две картинки рядом (pairs_of)
        self.old_clips = False   # читать и анимации прежних версий .ast (ast_directory): их просят эффекты ударов
        self.cloths = None       # список — складывать сюда навесные вещи с тканью: по ним её двигает boss_sway
        self.law = 1             # закон ткани, число поля cloth: 2 — читать и прежний вид физики (physics_of), а кости вещи,
        #                          которых тело не ведёт, строить от их же родителей (follow)

        self.springs = {}        # навесная вещь (имя .ao строчными) -> её свойства физики вместо записанных (поле правила springs)

    def say(self, depth, text):
        self.log('  ' * depth + text)

    def ao_info(self, path, _seen=None):
        """Сетка, скелет и навесные части .ao — с тем, что он наследует (extends). hide — {сетка .sm строчными: имена её
        частей, которые .ao прячет (hide_segments)}; ключ None — строка hide_segments до первой skin: все сетки блока."""
        _seen = _seen if _seen is not None else set()
        info = {'skins': [], 'skeleton': None, 'attach': [], 'moved': [], 'fixed': None, 'shared': [], 'over': None, 'physics': {}, 'shape_mats': {}, 'hide': {}, 'groups': {}, 'by_group': None}
        if path.lower() in _seen:
            return info
        _seen.add(path.lower())
        if path.lower().endswith('.fmt'):                      # на кости висит сама сетка: меч, который летит Жеонору в руку
            return dict(info, fixed=path)
        try:
            t = self.files.text(path)
        except KeyError:
            return info
        t = re.sub(r"'\[.*?\]'", "''", t, flags=re.S)          # встроенный JSON (списки событий)
        for m in re.finditer(r'^\s*extends\s+"([^"]+)"', t, re.M):
            base = m.group(1)
            if base.lower() in ('metadata/parent', 'nothing'):
                continue
            b = self.ao_info(base if base.lower().endswith('.ao') else base + '.ao', _seen)
            for k in ('skins', 'skeleton', 'fixed', 'shared', 'over', 'by_group'):
                info[k] = info[k] or b[k]
            info['attach'] += b['attach']
            info['moved'] += b['moved']
            info['shape_mats'].update(b['shape_mats'])
            info['physics'].update(b['physics'])
            info['groups'].update(b['groups'])
            for sm, names in b['hide'].items():
                info['hide'].setdefault(sm, set()).update(names)
        # все сетки блока SkinMesh (у костяного змея их семь: руки, грудь, голова, шея, хвост); свои — вместо унаследованных
        skins = re.findall(r'\bskin\s*=\s*"([^"]+)"', t)
        if skins:
            info['skins'] = skins
        # подмена материала части сетки: «spineShape = "…/SULPHITERattlecagec.mat:0"» в блоке SkinMesh (свои — поверх
        # унаследованных): так разновидность одной модели получает свою текстуру
        for body in re.findall(r'\bFixedMesh\s*\{(.*?)\}', t, re.S):          # у неподвижной вещи — так же: косы Тариэля сняты с чужой сетки
            info['shape_mats'].update(re.findall(r'^\s*([^\s="]+)\s*=\s*"([^"]+?\.mat)(?::[\d ]*)?"', body, re.M))
        block = re.search(r'\bSkinMesh\s*\{(.*?)\}', t, re.S)
        if block:
            for name, mat in re.findall(r'^\s*([^\s="]+)\s*=\s*"([^"]+?\.mat)(?::[\d ]*)?"', block.group(1), re.M):      # имя бывает и «armour_laserBeam|beam|beamShape»
                if name != 'skin':
                    info['shape_mats'][name] = mat
            # части сетки, которые игра прячет: «hide_segments = "Bell_ClapperShape,Bell_mainShape"» — строка под skin
            # (колокол вороны: в боевой стойке его нет, в стойке с колоколом его вешает другая вещь); свои — поверх
            # унаследованных
            sm = None
            for line in block.group(1).splitlines():
                m = re.match(r'\s*skin\s*=\s*"([^"]+)"', line)
                if m:
                    sm = m.group(1).lower()
                    continue
                m = re.match(r'\s*hide_segments\s*=\s*"([^"]*)"', line)
                if m:
                    info['hide'].setdefault(sm, set()).update(x.strip() for x in m.group(1).split(',') if x.strip())
        for key, pat in (('skeleton', r'\bskeleton\s*=\s*"([^"]+)"'), ('fixed', r'\bfixed_mesh\s*=\s*"([^"]+)"')):
            m = re.search(pat, t)
            if m:
                info[key] = m.group(1)
        # кости навесной вещи, которые берут позу одноимённых костей тела (браслеты Бодаха — по костям его рук)
        m = re.search(r'\battachment_bones\s*=\s*"([^"]*)"', t)
        if m:
            info['shared'] = m.group(1).split()
        # то же через группы костей: «attachment_groups = "<группа тела> <своя группа>"» — кости двух групп стоят парами по
        # порядку, имена бывают разные (плащ Медведя: chest_jntBnd тела ведёт его корень)
        for name, bones in re.findall(r'\bbone_group\s*=\s*"(\S+) (?:true|false) ([^"]+)"', t):
            info['groups'][name] = bones.split()
        m = re.search(r'\battachment_groups\s*=\s*"(\S+) (\S+)"', t)
        if m:
            info['by_group'] = m.groups()
        block = re.search(r'\bClientAnimationController\s*\{(.*?)\}', t, re.S)
        if block:
            info['physics'].update({k: float(v) for k, v in re.findall(r'^\s*(\w+)\s*=\s*(-?\d+(?:\.\d+)?)\s*$', block.group(1), re.M)})
            info['physics'].update({k: 0.0 for k in re.findall(r'^\s*(enable_collisions)\s*=\s*"?false', block.group(1), re.M | re.I)})
        # вещь сама называет кость тела, на которой висит (перья на поясе Атзири: в списке тела — корень, у вещи — spine_2_jntBnd)
        m = re.search(r'\battach_bone_override\s*=\s*"([^"]+)"', t)
        if m:
            info['over'] = m.group(1)
        block = re.search(r'^AttachedAnimatedObject\s*\{(.*?)^\}', t, re.M | re.S)
        if block:
            for a, own in re.findall(r'attached_object\s*=\s*"([^"]+)"((?:\s*attached_object_\w+\s*=\s*"?[^"\n]*"?)*)', block.group(1)):
                bone, _, obj = a.partition(' ')
                info['attach'].append((bone, obj.strip()))
                own = dict(re.findall(r'attached_object_(translation|rotation|scale)\s*=\s*"([^"]*)"', own))
                info['moved'].append(moved(**{k: [float(x) for x in v.split()] for k, v in own.items() if v != 'ignore'}))      # ignore — не поворачивать с костью: так только у баллист
        return info

    def script_shows(self, types):
        """Части, которые сценарий монстра показывает в каком-нибудь состоянии или событии: файлы типа объекта
        (types — BaseMonsterTypeIndex разновидности и InheritsFrom; .ot, .otc, .ots с тем, что они наследуют), вызовы
        ShowMeshSegment(s), ShowAttachedMeshSegments, Show…BySubstring и ShowAllMeshSegments. Призрак Лакланна прячет в .ao
        все части, а с началом боя сценарий показывает их все (ShowAllMeshSegments) — в бою они видны.
        -> {all: показывает все части тела, names: имена, subs: части имён}."""
        out = {'all': False, 'names': set(), 'subs': set()}
        seen = set()

        def read(path):
            if path.lower() in seen:
                return
            seen.add(path.lower())
            try:
                t = self.files.text(path)
            except KeyError:
                return
            t = re.sub(r'//[^\n]*', '', t)
            for fn, args in re.findall(r'\b(Show\w*MeshSegments?\w*)\s*\(([^()]*)\)', t):
                names = {x.strip() for x in args.split(',') if x.strip()}
                if fn == 'ShowAllMeshSegments':
                    out['all'] = True
                elif fn.endswith('BySubstring'):
                    out['subs'] |= names
                else:
                    out['names'] |= names
            for m in re.finditer(r'^\s*extends\s+"([^"]+)"', t, re.M):
                if m.group(1).lower() not in ('metadata/parent', 'nothing'):
                    read(m.group(1) + path[path.rfind('.'):])
        for ot in types:
            for ext in ('.ot', '.otc', '.ots'):
                read(ot + ext)
        return out

    def hidden_of(self, info, sm, depth):
        """Имена частей сетки sm, которые не рисуются: их прячет .ao (hide_segments), а сценарий монстра не показывает
        ни в каком состоянии (script_shows; ShowAllMeshSegments — части тела)."""
        hide = info['hide'].get(sm.lower(), set()) | info['hide'].get(None, set())
        if not hide:
            return set()
        if depth == 0 and self.shows['all']:
            back = set(hide)
        else:
            back = {n for n in hide if n in self.shows['names'] or any(s in n for s in self.shows['subs'])}
        if back:
            self.notes.append(('hide-lifted', sm, sorted(back)))
        return hide - back

    def sm_info(self, path):
        t = self.files.text(path)
        smd_path = re.search(r'SkinnedMeshData\s+"([^"]+)"', t).group(1)
        mats = re.findall(r'^\s*"([^"]+\.mat)"\s+(\d+)', t, re.M)
        bb = re.search(r'BoundingBox\s+([-\d.e ]+)', t)
        box = [float(x) for x in bb.group(1).split()[:6]] if bb else None
        return smd_path, [(m, int(n)) for m, n in mats], box

    def sm_mats(self, path):
        """Материалы частей .sm — и пустые («"" 5»): таким частям материал даёт .ao предмета (shape_mats), а не даст — их не видно. sm_info пустых не называет, и
        части после них съезжали бы на чужой материал или пропадали: у смерча Яманры так пропал весь столб."""
        return [(m, int(n)) for m, n in re.findall(r'^\s*"([^"]+\.mat|)"\s+(\d+)\s*$', self.files.text(path), re.M)]

    def _mat(self, mat_path):
        try:
            return json.loads(self.files.text(mat_path))
        except (KeyError, ValueError, UnicodeDecodeError):
            return None

    def glows(self, mat_path):
        """У материала есть слой свечения (Glow…): цвет модели в игре даёт и он, а снимок его не рисует."""
        j = self._mat(mat_path)
        return bool(j) and any('glow' in g.get('parent', '').rsplit('/', 1)[-1].lower() for g in j.get('graphinstances', []))

    def glow_of(self, mat_path):
        """Свечение материала, которое можно нарисовать: (маска Glow_TEX, таблица цвета {R, G, B: точки кривой}) — слой
        GlowAdd и его таблица Channel_LookUpColor («Color Look Up RGB»: значение маски -> цвет); нет того или другого —
        None."""
        j = self._mat(mat_path)
        if not j:
            return None
        tex = table = None
        for g in j.get('graphinstances', []):
            for cp in g.get('custom_parameters', []):
                for p in cp.get('parameters', []):
                    if not isinstance(p, dict):
                        continue
                    if cp.get('name') == 'Glow_TEX' and str(p.get('path', '')).lower().endswith('.dds'):
                        tex = p['path']
                    if cp.get('name') == 'Color Look Up RGB' and all(isinstance(p.get(k), dict) for k in 'RGB'):
                        table = {k: p[k].get('points') or [] for k in 'RGB'}
        return (tex, table) if tex and table else None

    def material_kind(self, mat_path):
        """'cutout' — альфа текстуры режет дырки; 'blend' — наложенное свечение (не рисуется); 'opaque' — в альфе иное."""
        j = self._mat(mat_path)
        if j is None:
            return 'opaque'
        graphs = ' '.join(g.get('parent', '') for g in j.get('graphinstances', [])).lower()
        if 'addablend' in graphs or 'alphablend' in graphs or 'additive' in graphs:
            return 'blend'
        if 'alphatest' in graphs:
            return 'opaque' if self.solid(j) else 'cutout'
        return 'opaque'

    def solid(self, j):
        """Непрозрачность материала j — число, а не альфа текстуры. Граф поверхности сам кладёт её в AlbedoColor.w; у одних это
        альфа картинки (DielectricSpecGloss), у других — единица, а альфа картинки там сила блеска (SpecGlossSpecMaskOpaque: пила
        Раздувшегося мельника — с дырками от неё оставалась тень). Следующие графы цепочки передают её дальше или ставят свою."""
        last, graphs = None, [(g.get('parent', ''), g.get('custom_parameters') or ()) for g in j.get('graphinstances', [])]
        for g, params in graphs:
            last = self.opacity_of(g, params) or last
        if last == 'number' and hasattr(self.files, 'touch'):
            for g, _params in graphs:  # в отпечаток петли графы идут, только когда меняют вид: остальным петлям они ничего нового
                self.files.touch(g)    # не говорят, а с лишней записью инструмент переснял бы их все
        return last == 'number'

    def opacity_of(self, graph, params=()):
        """Откуда граф берёт непрозрачность: 'number' — число, 'picture' — картинка или расчёт, None — не трогает. Идём от
        AlbedoColor.w назад: умножить прежнюю на число (и на число с линейки времени) — рисунка в ней от этого нет; у графа с
        выбором идёт ветка, которую называют параметры материала (params — его custom_parameters). Камень в руках Менмека
        гаснет, только когда босс умирает: от альфы картинки вместо него оставалась пустая рамка."""
        if graph not in self.opacity:
            try:
                j = json.loads(getattr(self.files, 'files', self.files).text(graph))
            except (KeyError, ValueError, UnicodeDecodeError):
                j = {}
            into = {}
            for x in j.get('links', []):
                into.setdefault((x['dst'].get('type'), x['dst'].get('index')), []).append(x)
            self.opacity[graph] = (into, {(n.get('type'), n.get('index')): n for n in j.get('nodes', [])})
        into, nodes = self.opacity[graph]
        given = {x.get('name'): (x.get('parameters') or [{}])[0] for x in params}

        def source(node, slot=None):
            x = next((x for x in into.get(node, []) if slot is None or x['dst'].get('variable') == slot), None)
            return x and (x['src'].get('type'), x['src'].get('index'))

        def count(node):
            n = nodes.get(node) or {}
            p = given.get(n.get('custom_parameter')) if n.get('custom_parameter') in given else (n.get('parameters') or [{}])[0]
            return (p or {}).get('value', 0) if node and node[0] == 'ConstantUInt' else None

        def kind(node, deep=0):
            t = node[0] if node and deep < 40 else ''
            if t == 'InputAlbedoColor':
                return None
            if t in ('ConstantPixel', 'ConstantFloat', 'One', 'TimelineFloat'):
                return 'number'
            if t in ('Saturate', 'Dummy', 'Dummy3', 'MultiplyIndirectLight'):
                return kind(source(node, 'in_albedo' if t == 'MultiplyIndirectLight' else None), deep + 1)
            if t in ('Multiply', 'SelectFloat3'):
                two = [source(node, 'a'), source(node, 'b')]
                if t == 'SelectFloat3':
                    test = source(node, 'condition')
                    x, y = (count(source(test, k)) for k in 'ab') if test and test[0] == 'EqualsUInt' else (None, None)
                    two = two if x is None or y is None else two[int(x == y):][:1]
                got = {kind(n, deep + 1) for n in two}
                return got.pop() if len(got) == 1 else None if got == {None, 'number'} and t == 'Multiply' else 'picture'
            return 'picture'

        got = {kind((x['src'].get('type'), x['src'].get('index'))) for node, xs in into.items() if node[0] == 'AlbedoColor'
               for x in xs if 'w' in (x['dst'].get('swizzle') or 'xyzw')} - {None}
        return 'picture' if 'picture' in got else 'number' if got else None

    def pairs_of(self, graph):
        """Параметры графа, где в одном файле две картинки рядом — слева цвет, справа блеск (узел SampleTextureAtlas2)."""
        if graph not in self.pairs:
            try:
                nodes = json.loads(getattr(self.files, 'files', self.files).text(graph)).get('nodes', [])
            except (KeyError, ValueError, UnicodeDecodeError):
                nodes = []
            self.pairs[graph] = {n.get('custom_parameter') for n in nodes if n.get('type') == 'SampleTextureAtlas2'}
        return self.pairs[graph]

    def halved(self, mat_path):
        """Цвет материала — левая половина его картинки: развёртка модели ложится на неё одну."""
        path = self.colour_texture(mat_path)
        return path is not None and any(
            cp.get('name') in self.pairs_of(g['parent']) for g in self._mat(mat_path).get('graphinstances', []) for cp in g.get('custom_parameters', [])
            if any(isinstance(p, dict) and p.get('path') == path for p in cp.get('parameters', [])))

    @staticmethod
    def _param_texture(j, name_re, beside=None):
        """Первая текстура .dds (не из Art/particles) параметра графа, чьё имя подходит под name_re, или None. beside — папка
        Art/particles, из которой картинка всё же годится."""
        for g in j.get('graphinstances', []):
            for cp in g.get('custom_parameters', []):
                if re.search(name_re, cp.get('name', ''), re.I):
                    for p in cp.get('parameters', []):
                        path = isinstance(p, dict) and p.get('path') or ''
                        if path.lower().endswith('.dds') and (not path.lower().startswith('art/particles')
                                                             or path.rsplit('/', 1)[0].lower() == beside):
                            return path
        return None

    def colour_texture(self, mat_path):
        """Цветная текстура материала или None (эффекты, шум, нет файла). По порядку: параметр графа Albedo… / Colour_TEX /
        Diffuse / BaseColour; файл с цветом по имени в textures; нет их — параметр с «colour» в имени (ColourSpecular_TEX
        графа 2ptSpecGloss: оружие Палача, колокол вороны); нет и его — Albedo… из Art/particles, если картинка лежит в одной
        папке с самим материалом: так собран Косис, у него там всё, и тело, и мечи. Общий шум лежит в других папках."""
        j = self._mat(mat_path)
        if j is None:
            return None
        path = self._param_texture(j, r'albedo|colou?r_tex|diffuse|basecolou?r')
        if path:
            return path
        names = [x.get('filename', '') for x in j.get('textures', [])]
        names = [n for n in names if n.lower().endswith('.dds')]
        good = [n for n in names if COLOUR.search(n.rsplit('/', 1)[-1]) and not n.lower().startswith('art/particles')]
        if good:
            return good[0]
        return self._param_texture(j, r'colou?r') or self._param_texture(
            j, r'albedo|colou?r_tex|diffuse|basecolou?r', mat_path.rsplit('/', 1)[0].lower())

    def skeleton(self, path, anim=None, add=None):
        """Скелет .ast; anim — дорожки этой анимации (tracks), add — дорожки добавочного слоя (append_anim)."""
        d = self.files.get(path)
        r, al, base = ast_directory(d, self.old_clips)
        out = {'bones': r['bones'], 'parents': ast_parents(r['bones']), 'anims': al, 'tracks': None, 'anim': None,
               'add': None, 'tints': {}}
        if anim and al:
            u = self.files.oodle.unbundle(d[base:])
            a = next(x for x in al if x['name'] == anim)
            out['tracks'] = ast_tracks(u[a['off']:a['off'] + a['size']], len(r['bones']), 7 if r['ver'] == 9 else 8, out['tints'])
            out['anim'] = a
            b = next((x for x in al if x['name'] == add), None) if add else None
            if b is not None:
                out['add'] = ast_tracks(u[b['off']:b['off'] + b['size']], len(r['bones']))
        return out

    def visible(self, mesh, shape_mat, hidden, src, depth):
        """Сетка без частей, которые .ao прячет (hidden — их имена): (сетка, материалы её частей). У оставшихся частей
        index — их номера в исходной сетке (для заметок); ничего не спрятано — те же сетка и материалы."""
        names = mesh.get('names') or []
        gone = {si for si, name in enumerate(names) if name in hidden and si < len(mesh['ranges'])}
        if not gone:
            return mesh, shape_mat
        for si in sorted(gone):
            self.say(depth, '  shape %d: %s — hidden by the .ao (hide_segments), skipped' % (si, names[si]))
            self.notes.append(('shape-hidden', src, si, names[si]))
        keep = [si for si in range(len(mesh['ranges'])) if si not in gone]
        mats = [shape_mat[si] if si < len(shape_mat) else (shape_mat[-1] if shape_mat else None) for si in keep]
        return dict(mesh, ranges=[mesh['ranges'][si] for si in keep], names=[names[si] for si in keep if si < len(names)],
                    index=keep), mats

    def shapes(self, mesh, shape_mat, pos, src, depth):
        out, names = [], mesh.get('names') or []
        index = mesh.get('index')            # номера частей в исходной сетке, если часть её спрятана (visible)
        for si, (st, cnt) in enumerate(mesh['ranges']):
            mat = shape_mat[si] if si < len(shape_mat) else (shape_mat[-1] if shape_mat else None)
            tex = self.colour_texture(mat) if mat else None
            kind = self.material_kind(mat) if mat else 'opaque'
            if not tex or kind == 'blend':
                n = index[si] if index else si
                self.say(depth, '  shape %d: material %s — %s, skipped' % (n, mat, 'a blend layer' if tex else 'no colour texture'))
                self.notes.append(('shape-skipped', src, n, 'blend' if tex else 'no-colour'))
                continue
            if self.glows(mat):
                self.notes.append(('glow', mat))
            out.append({'pos': pos, 'raw': mesh['pos'], 'uv': mesh['uv'], 'faces': mesh['tri'][st // 3:(st + cnt) // 3], 'texture': tex,
                        'cutout': kind == 'cutout', 'from': src, 'depth': depth, 'glow': self.glow_of(mat), 'half': self.halved(mat), 'mat': mat,
                        'shape': names[si] if si < len(names) else None})
        return out

    def fixed_parts(self, fmt_path, W, depth=0, other=None):
        """Части неподвижной сетки; other — {имя части: материал}, которым её покрыл сам .ao (FixedMesh)."""
        m = fmt_mesh(self.files.get(fmt_path), fmt_path)
        if other and m.get('names'):                            # без своей картинки цвета (молот царского колосса) остаётся прежний
            m['mats'] = [other[n] if n in other and self.colour_texture(other[n]) else mat for n, mat in zip(m['names'], m['mats'])]
        pos = transform(m['pos'], W) if W is not None else m['pos']
        self.say(depth, '%s: fixed mesh, %d vertices' % (fmt_path, len(pos)))
        return self.shapes(m, m['mats'], pos, fmt_path, depth)

    @staticmethod
    def follow(sk, info, body, parent_world, W_bind, near=True):
        """Кости навесной вещи, что встают по телу: из attachment_bones — парами с её же группой (paired); кости, что висят
        прямо на корне вещи (физика: браслеты Бодаха), — на ближайшей из них, кроме самого корня, так же, как в позе
        сборки. {номер: мировая матрица в осях вещи} или None — общих костей нет."""
        back = np.linalg.inv(parent_world) if parent_world is not None else np.eye(4)
        fixed = {i: body[n] @ back for i, n in paired(sk, info, body).items()}
        if not fixed:
            return None
        if not near:
            return fixed                 # закон 2: полосы юбки Азинии — от корня юбки, а не за поясницей, которая рядом
        par = sk['parents']
        anchors = [i for i in fixed if par[i] >= 0] or list(fixed)      # корень вещи — опора, только когда другой нет: складки
        # мантии Вруна висят у своих ног, а не ровно под поясом, и закреплена её ткань за бёдра
        at = np.array([W_bind[j][3, :3] for j in anchors])
        for i in range(len(sk['bones'])):
            if i in fixed or par[i] < 0 or par[par[i]] >= 0:
                continue                 # корень вещи и кости глубже второго уровня строятся от родителя
            j = anchors[int(np.argmin(((at - W_bind[i][3, :3]) ** 2).sum(1)))]
            fixed[i] = W_bind[i] @ np.linalg.inv(W_bind[j]) @ fixed[j]
        return fixed

    def balls(self, skins, W_bind, glob):
        """Капсулы тела в его позе: шары из хвоста сеток, парами по связкам; шар без связки — сам по себе."""
        out = []
        for sm in skins:
            path, _mats, box = self.sm_info(sm)
            data = self.files.get(path)
            ph = physics_of(data, smd(data, path, box), self.law > 1)
            if not ph:
                continue
            at = [(np.append(c, 1.0) @ np.linalg.inv(W_bind[b]) @ glob[b])[:3] for c, _r, b in ph['balls']]
            size = [r for _c, r, _b in ph['balls']]
            pairs = ph['links'] + [(i, i) for i in range(len(at)) if not any(i in x for x in ph['links'])]
            out += [(at[i], size[i], at[j], size[j]) for i, j in pairs]
        return out

    @staticmethod
    def led(sk, info, body, parent_world):
        """Кости вещи, что ведёт группа костей тела (attachment_groups): {номер: мировая матрица в осях вещи} или {}. Остальные
        строятся от них и от корня вещи: он и так стоит на кости тела, полы юбки висят на нём, а не идут за бедром."""
        back = np.linalg.inv(parent_world) if parent_world is not None else np.eye(4)
        own = {}
        for i, b in enumerate(sk['bones']):
            own.setdefault(b['name'], i)
        return {own[mine]: body[his] @ back for his, mine in grouped(info, body) if mine in own and his in body}

    def own_bone(self, obj):
        """Кость тела, которую вещь называет сама (attach_bone_override), или None. Читается мимо отпечатка петли: вещь,
        которую рисуют, запишет себя сама, а свет и частицы без сетки петле ничего нового не говорят."""
        if not obj.lower().endswith('.ao'):
            return None
        files = self.files
        self.files = getattr(files, 'files', files)
        try:
            return self.ao_info(obj)['over']
        finally:
            self.files = files

    def held_parts(self, obj, W, depth=0, body=None):
        """Навесная или держимая вещь: .ao (своя сетка и скелет; анимация — из строки стойки файла действий, если она
        там названа) или неподвижная .fmt. body — {имя кости: мировая матрица} того, на ком она висит."""
        if obj.lower().endswith('.fmt'):
            return self.fixed_parts(obj, W, depth)
        return self.parts_of(obj, self.subs.get(obj.lower()), 0.0, W, depth, body=body)

    def parts_of(self, ao_path, anim=None, frame=0.0, parent_world=None, depth=0, skin_sm=None, extra=(), pick=None,
                 body=None):
        """Части .ao и его навесных частей: [{pos (в позе, пространство игры), raw (как в файле сетки), uv, faces, texture, cutout, from}].
        skin_sm — .sm вместо своего (MonsterArmour разновидности); extra — [(кость, объект)] ещё держимые вещи;
        pick — функция выбора анимации стойки по списку анимаций скелета (по умолчанию idle_name); body — {имя кости:
        мировая матрица} того, на ком вещь висит: кости из attachment_bones вещи встают по ним."""
        info = self.ao_info(ao_path)
        out = []
        skins = [skin_sm] if skin_sm else info['skins']
        if not skins:
            if info['fixed']:
                return self.fixed_parts(info['fixed'], parent_world, depth, info['shape_mats'])
            self.say(depth, '%s: no skin mesh — skipped' % ao_path)
            self.notes.append(('no-mesh', ao_path))
            return out
        sk = None
        W_bind = W_pose = None
        swing = info['physics'].get('enclosure_angle', 0) if body and ao_path.lower() in HANGS else 0
        if info['skeleton']:
            sk0 = self.skeleton(info['skeleton'])
            names = [x['name'] for x in sk0['anims']]
            base = (anim or '').partition('@')[0]                        # «анимация@градусы» — тело уже повёрнуто; вещь на кости повёрнута вместе с ней
            a = (anim if depth == 0 else base) if base in names else (pick or idle_name)(sk0['anims'], info)
            try:
                sk = self.skeleton(info['skeleton'], a, self.append if depth == 0 else None) if a else sk0
            except (ValueError, StopIteration, struct.error) as e:
                self.say(depth, '%s: animation %s not read (%s) — bind pose' % (ao_path, a, e))
                self.notes.append(('anim-not-read', ao_path, a, str(e)))
                sk, a = sk0, None
            W_bind = world(sk)
            fixed = self.follow(sk, info, body, parent_world, W_bind, self.law < 2) if body and info['shared'] else None
            led = self.led(sk, info, body, parent_world) if body else {}
            drape = bool(led) and not pulled(info)
            if led:
                W_pose = world(sk, None if drape or not sk['tracks'] else frame, led)
            elif fixed:
                # вещь с костями тела своих анимаций в бою не играет: кости тела — по телу, остальные — как в позе сборки
                W_pose = world(sk, None, fixed)
            else:
                W_pose = world(sk, frame) if sk['tracks'] else W_bind
            if not a:
                self.notes.append(('bind-pose', ao_path, depth))
            self.say(depth, '%s: skeleton %d bones, animation %s' % (ao_path, len(sk['bones']), a))
        for sm in skins:
            smd_path, mats, box = self.sm_info(sm)
            m = smd(self.files.get(smd_path), smd_path, box)
            pos = m['pos']
            if not len(pos):
                # пустая сетка-заготовка (у «оживлённого оружия» Жеонора видимое — навешенный меч): рисовать нечего
                self.say(depth, '  %s: empty mesh' % sm)
                continue
            if sk is not None:
                nb = len(sk['bones'])
                if drape and m['bones'].max() < nb:
                    cloth = physics_of(self.files.get(smd_path), m, self.law > 1)
                    if cloth and len(cloth['tri']):
                        W_anim = world(sk, frame, led) if sk['tracks'] else None
                        W_pose, drape = settle(sk, cloth, W_bind, W_pose, W_anim, parent_world, body, info['physics'].get('animation_force_factor', 0.0)), False
                if swing and m['bones'].max() < nb:
                    W_pose, swing = hang(sk, m, W_bind, W_pose, parent_world, swing), 0
                if m['bones'].max() < nb:
                    pos = skin(m['pos'], m['bones'], m['weights'], W_bind, W_pose)
                    reach = np.abs(m['pos']).max() * 20 + 100
                    if not np.isfinite(pos).all() or np.abs(pos).max() > reach:
                        self.say(depth, '%s: posed vertices fly off — bind pose kept' % sm)
                        self.notes.append(('fly-off', sm, depth))
                        pos = m['pos']
                else:
                    self.say(depth, '%s: bone index %d >= %d bones — bind pose kept' % (sm, m['bones'].max(), nb))
                    self.notes.append(('bone-index', sm, depth))
            if parent_world is not None:
                pos = transform(pos, parent_world)
            shape_mat = []
            for mat, cnt in mats:
                shape_mat += [mat] * cnt
            if info['shape_mats'] and m.get('names'):
                while len(shape_mat) < len(m['ranges']):
                    shape_mat.append(shape_mat[-1] if shape_mat else None)
                hit = [si for si, nm in enumerate(m['names']) if nm in info['shape_mats'] and si < len(shape_mat)]
                for si in hit:
                    shape_mat[si] = info['shape_mats'][m['names'][si]]
                if hit:
                    self.notes.append(('material-override', sm, len(hit)))
            # части, которые .ao прячет у этой сетки (hide_segments под её skin), а сценарий не показывает, — по именам
            # частей; имён нет — заметка
            hidden = self.hidden_of(info, sm, depth)
            if hidden and not m.get('names'):
                self.notes.append(('hide-unread', sm, sorted(hidden)))
            self.say(depth, '  %s: %d vertices' % (sm, len(pos)))
            m, shape_mat = self.visible(m, shape_mat, hidden, sm, depth)
            got = self.shapes(m, shape_mat, pos, sm, depth)
            out += got
            if self.cloths is not None and got and body is not None and sk is not None and m['bones'].max() < len(sk['bones']):
                whole = smd(self.files.get(smd_path), smd_path, box)
                cloth = physics_of(self.files.get(smd_path), whole, self.law > 1)
                if cloth and len(cloth['tri']):
                    self.cloths.append({'key': (ao_path.lower(), sm.lower()), 'cloth': cloth, 'sk': sk, 'mesh': m, 'bind': W_bind, 'pose': W_pose,
                                        'up': parent_world, 'balls': body.balls(), 'told': dict(info['physics'], **self.springs.get(ao_path.lower().rsplit('/', 1)[-1], {})), 'parts': got, 'law': self.law})
        used = set()
        for (bone, obj), own in zip(list(info['attach']) + list(extra), info['moved'] + [None] * len(extra)):
            if sk is None:
                continue
            if bone in used and (bone, obj) in extra:
                self.say(depth, '  %s: bone %s already holds an attachment — skipped' % (obj, bone))
                continue
            names = [b['name'] for b in sk['bones']]
            if bone == '<root>':
                bone = names[0]
            over = self.own_bone(obj)
            if over in names:
                bone = over
            if bone not in names:
                # кости оружия у части ригов названы иначе: aux_R_Weapon_attachment …
                alt = sorted((n for n in names if bone.lower() in n.lower()), key=lambda n: (n.endswith('_02'), len(n)))
                if not alt:
                    self.say(depth, '  attachment %s on unknown bone %s — skipped' % (obj, bone))
                    self.notes.append(('attach-bone-unknown', obj, bone))
                    continue
                bone = alt[0]
            used.add(bone)
            glob = [w @ parent_world for w in W_pose] if parent_world is not None else W_pose
            Wp = glob[names.index(bone)] if own is None or self.law < 2 else own @ glob[names.index(bone)]      # сдвиг и поворот — с закона 2
            try:
                got = self.held_parts(obj, Wp, depth + 1, Body(zip(names, glob), info['groups'], lambda: self.balls(skins, W_bind, glob)))
                if depth == 0:
                    for p in got:
                        p['attach'] = (bone, obj)       # вещь верхнего уровня: кость и объект (для кадра по телу)
                out += got
            except (KeyError, ValueError, AttributeError, struct.error) as e:
                self.say(depth, '  attachment %s failed: %s' % (obj, e))
                self.notes.append(('attach-failed', obj, str(e)))
        return out


def riders_of(files, told):
    """riders стойки правила — {by: .ao, clip: 'idle_%02d', why}: тела, которые едут на боссе сами по себе (тринадцать ползунов Яманры). В бою это
    отдельные монстры, и его собственный файл о них молчит; на какие кости их сажают, говорит другой предмет игры того же скелета — строками
    AddAttachedObjectToBones( '<объект>', <кость>, <номер> ). Своё движение каждого лежит в его скелете под номером из имени кости.
    -> [(кость, объект, анимация)] по порядку файла."""
    got = re.findall(r"AddAttachedObjectToBones\(\s*'([^']+)'\s*,\s*(\w+?_(\d+))\s*,\s*\d+\s*\)", files.text(told['by']))
    if not got:
        raise Refused('правило: %s ни на кого никого не сажает (AddAttachedObjectToBones)' % told['by'])
    return [(bone, obj, told['clip'] % int(n)) for obj, bone, n in got]


# служебные кости риги: стоят в начале координат, и по ним ничего не встаёт (доля анимации в физике ткани). Без этого пояс
# Чёрнозева с бусинами вставал у его ног
TECHNICAL = ('aux_animation_control_ratio',)
# навесные вещи, которые игра роняет физикой, а в позе сборки они торчат вбок: цепи на руках Стенора, рукав Вандрота. Правило
# для всех (вещь без притяжения к анимации и с большим enclosure_angle) хуже: волосы Ареагны закрывают лицо, голова волка
# Бейры переворачивается, плащ Паулия проходит сквозь ногу
HANGS = ('metadata/monsters/colossussentinels/colossussentinel_02/attachments/chains.ao',
         'metadata/monsters/leagueabyss/blackblood/doomboss/attachments/abyssdoomboss/adblsleeve.ao')


class Body(dict):
    """Кости того, на ком висит вещь: {имя: мировая матрица}; groups — его группы костей ({имя: [кости]}); balls() — капсулы,
    сквозь которые ткань не проходит: [(a, радиус, b, радиус)] в мировых осях."""
    def __init__(self, bones, groups=None, balls=None):
        super().__init__(bones)
        self.groups = groups or {}
        self.balls = balls or (lambda: [])


def paired(sk, info, body):
    """{номер кости вещи: кость тела} из attachment_bones = "<кости тела…> <своя группа>": кости тела и кости группы
    стоят парами по порядку. Имена часто разные: кандалы Замурованной ярости — L_elbow_b_Twist_jntBnd на
    L_elbow_b_Twist_jntBnd_2 тела, корень юбки — на hip_jntBnd. Слова, которых у тела нет, пары не занимают (у Тривиана перед
    костями лишнее «child_attach false»). Группы нет или она другой длины — кость та же, если имена равны без приставок
    aux_ / phys_ / phys_skinned_ и конца _jntBnd (юбка Черночелюста: aux_L_skirt_01 и phys_L_skirt_01_jntBnd)."""
    own, keys = {}, {}
    for i, b in enumerate(sk['bones']):
        own.setdefault(b['name'], i)
        keys.setdefault(bone_key(b['name']), i)
    his, group = info['shared'][:-1], info.get('groups', {}).get(info['shared'][-1])
    if group and len(group) != len(his):
        his = [n for n in his if n in body]
    if group and len(group) == len(his):
        return {own[g]: n for n, g in zip(his, group) if g in own and n in body and n not in TECHNICAL}
    return {keys[bone_key(n)]: n for n in info['shared'] if bone_key(n) in keys and n in body and n not in TECHNICAL}


def grouped(info, body):
    """Пары (кость тела, кость вещи) у вещи, что крепится группой (attachment_groups), или []."""
    if not info.get('by_group'):
        return []
    his, mine = info['by_group']
    return list(zip(getattr(body, 'groups', {}).get(his) or [], info['groups'].get(mine) or []))


def pulled(info):
    """Держит ли физика вещь у её анимации. animation_force_factor — сколько ускорения на единицу отхода: у плаща Медведя
    100, у ветвей Древокорня 10 — анимация и видна; у юбки Олрота 1 — слабее тяжести, полы висят, как в позе сборки, хотя
    анимация разводит их в стороны. Без строки — держит."""
    return info['physics'].get('animation_force_factor', 10.0) >= 5.0


def physics_of(data, m, old=False):
    """Физика в хвосте .smd: шары тела, что не пускают ткань, с парами-капсулами, и сама ткань — точки, треугольники и номера
    закреплённых точек. -> {balls: [(центр, радиус, кость)], links: [(шар, шар)], pos, bones, weights, tri, pins} или None:
    хвоста нет, вид не тот или в нём есть формы, которых мы не читаем. old — читать и прежний вид, у которого впереди нет
    номера: так записаны 400 навесных вещей чудовищ 1.0.1.2.2 (юбка Азинии), нового вида — 910."""
    k = m['end']
    if data[0] == 3 and m.get('names'):
        k += 4 + 4 * len(m['names']) + sum(2 * len(x) for x in m['names'])        # у версии 3 имена частей — перед физикой
    if len(data) < k + 32:
        return None
    head = struct.unpack_from('<8I', data, k)
    if old and not head[0]:
        head, k = (4,) + head[:7], k - 4
    kind, x, balls, links, y, verts, idx, pins = head
    if kind != 4 or x or y:
        return None
    k += 32
    out = {'balls': [], 'links': []}
    for _ in range(balls):
        if len(data) < k + 24:
            return None
        cx, cy, cz, r, bone, ln = struct.unpack_from('<4f2I', data, k)
        out['balls'].append((np.array([cx, cy, cz]), r, bone))
        k += 24 + ln
    if len(data) != k + 8 * links + 44 * verts + 4 * (idx + pins) or idx % 3:
        return None
    out['links'] = [struct.unpack_from('<2I', data, k + 8 * i) for i in range(links)]
    k += 8 * links
    v = np.frombuffer(data, np.dtype([('pos', '<3f4'), ('bones', '<4u4'), ('weights', '<4f4')]), verts, k)
    k += 44 * verts
    out.update(pos=v['pos'].astype(float), bones=v['bones'].astype(int), weights=v['weights'].astype(float),
               tri=np.frombuffer(data, '<u4', idx, k).reshape(-1, 3).astype(int), pins=np.frombuffer(data, '<u4', pins, k + 4 * idx).astype(int))
    return out


def fall(x, tri, pins, rest, balls, pull=0.0, target=None, steps=360):
    """Ткань под своей тяжестью: x — точки (z вниз), rest — они же в позе сборки (длины нитей), pins стоят, balls —
    [(a, ra, b, rb)] капсулы, внутрь которых ткани нельзя; pull и target — тяга к анимации. Под землю ткань не уходит. ->
    точки, когда всё улеглось."""
    sides = np.unique(np.sort(np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1), axis=0)
    over, far = {}, set()
    for t in tri:
        for i in range(3):
            key = tuple(sorted((t[i], t[(i + 1) % 3])))
            if key in over:
                far.add(tuple(sorted((over[key], t[(i + 2) % 3]))))              # точки через общую сторону: ткань не складывается
            over[key] = t[(i + 2) % 3]
    pairs = [(sides, 1.0, False), (np.array(sorted(far)).reshape(-1, 2), 0.2, True)]
    pairs = [(p, np.linalg.norm(rest[p[:, 0]] - rest[p[:, 1]], axis=1), k, one) for p, k, one in pairs if len(p)]
    free = np.ones(len(x))
    free[pins] = 0.0
    held, x, was, dt = x.copy(), x.copy(), x.copy(), 1 / 60
    for _ in range(steps):
        push = np.zeros_like(x) if target is None else pull * (target - x)
        push[:, 2] += 981.0                                                      # тяжесть: единица игры — около сантиметра
        x, was = x + ((x - was) * 0.97 + push * dt * dt) * free[:, None], x
        for _i in range(16):
            for p, size, k, one in pairs:
                d = x[p[:, 1]] - x[p[:, 0]]
                n = np.maximum(np.linalg.norm(d, axis=1), 1e-6)
                off = (n - size) / n * k
                if one:
                    off = np.minimum(off, 0.0)
                w = free[p[:, 0]] + free[p[:, 1]]
                step = d * (off / np.maximum(w, 1.0))[:, None]
                move, count = np.zeros_like(x), np.zeros(len(x))
                np.add.at(move, p[:, 0], step)
                np.add.at(move, p[:, 1], -step)
                np.add.at(count, p.ravel(), 1.0)
                x = x + move * (free * 1.4 / np.maximum(count, 1.0))[:, None]
            for a, ra, b, rb in balls:
                ab = b - a
                s = np.clip(((x - a) @ ab) / max(float(ab @ ab), 1e-6), 0.0, 1.0)
                d = x - (a + s[:, None] * ab)
                n = np.maximum(np.linalg.norm(d, axis=1), 1e-6)
                x = x + d * (np.maximum(ra + s * (rb - ra) + 1.0 - n, 0.0) / n * free)[:, None]
            x[:, 2] = np.where(free > 0, np.minimum(x[:, 2], -1.0), x[:, 2])       # земля — z игры 0
        x[pins] = held[pins]
    return x


def settle(sk, cloth, W_bind, W_pose, W_anim, parent_world, body, pull):
    """Вещь из ткани ложится на тело (fall), и её физические кости (phys_…) встают по ткани: каждая ведёт себя, как ближайший к
    ней в позе сборки треугольник. -> мировые матрицы костей (в том же пространстве, что W_pose)."""
    up = parent_world if parent_world is not None else np.eye(4)
    rest, tri = cloth['pos'], cloth['tri']
    at = lambda W: transform(skin(rest, cloth['bones'], cloth['weights'], W_bind, W), up)
    x = fall(at(W_pose), tri, cloth['pins'], rest, body.balls(), pull, at(W_anim) if W_anim is not None else None)
    return cling(sk, cloth, W_bind, W_pose, transform(x, np.linalg.inv(up)))


def cling(sk, cloth, W_bind, W_pose, x):
    """Физические кости (phys_…) вещи — по ткани x (её точки в осях вещи): каждая ведёт себя, как ближайший к ней в позе сборки
    треугольник. -> мировые матрицы костей вещи."""
    rest, tri = cloth['pos'], cloth['tri']

    def frame(p):
        a, b, c = p[tri[:, 0]], p[tri[:, 1]], p[tri[:, 2]]
        n = np.cross(b - a, c - a)
        n = n / np.maximum(np.linalg.norm(n, axis=1), 1e-9)[:, None]
        e = (b - a) / np.maximum(np.linalg.norm(b - a, axis=1), 1e-9)[:, None]
        return (a + b + c) / 3, np.stack([e, np.cross(n, e), n], axis=1)         # строки — оси треугольника
    (c0, f0), (c1, f1) = frame(rest), frame(x)
    out = list(W_pose)
    for i, b in enumerate(sk['bones']):
        if b['name'].startswith('phys_'):
            j = int(np.argmin(((c0 - W_bind[i][3, :3]) ** 2).sum(1)))
            turn = np.eye(4)
            turn[:3, :3] = f0[j].T @ f1[j]
            turn[3, :3] = c1[j] - c0[j] @ turn[:3, :3]
            out[i] = W_bind[i] @ turn
    return out


def bone_key(name):
    """Имя кости без приставок aux_ / phys_ / phys_skinned_ и конца _jntBnd — по нему кость вещи узнаёт кость тела."""
    return re.sub(r'_jntBnd$', '', re.sub(r'^(aux_|phys_skinned_|phys_)', '', name))


def idle_name(anims, info=None):
    """Анимация стойки из списка скелета: idle_01, боевая стойка, любая idle, stance, walk; нет — первая."""
    names = [a['name'] for a in anims]
    for pat in (r'^idle_?0*1$', r'^combat_idle', r'^idle', r'idle', r'^stance', r'^walk'):
        for n in names:
            if re.search(pat, n, re.I):
                return n
    return names[0] if names else None
