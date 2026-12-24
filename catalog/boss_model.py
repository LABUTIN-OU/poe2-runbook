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
     весов. Версия 1 (старые предметы) — свой заголовок, вершина 32 байта.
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
одноимённым костям тела (имена — без aux_ / phys_ и _jntBnd), остальные — как в позе сборки относительно них."""
import json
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


def ast_tracks(blob, nbones, numbers=8):
    """Дорожки одной анимации: {кость: (масштабы, повороты, смещения)} — ключи numpy (t, значения). numbers — сколько
    чисел в заголовке дорожки: в версии 9 — семь."""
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
        off += 16 * c[6]                 # ключи (t, xyz) после смещений (риг Пираски)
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
    """Сетка с костями (.smd версии 3 или 1) и имена её частей (names): у версии 1 они стоят перед самой сеткой."""
    at = data.find(b'DOLm')
    if data[0] == 3 and at >= 0:
        m = geometry(data, at, box, path)
        m['names'] = shape_names(data, len(m['ranges']), m['end'])
        return m
    if data[0] == 1:
        (tris, verts, _u, shapes, slen) = struct.unpack_from('<IIBHI', data, 1)
        off = 16 + 24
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
    сразу за ними лежат в рамке, развёртка — обычные числа. Только сетка из одной части: границ частей в старом файле не читаем."""
    tris, verts, shapes = struct.unpack_from('<IIH', data, 1)
    if shapes != 1:
        raise ValueError('%s: old fixed mesh of %d parts not read yet' % (path, shapes))
    box = struct.unpack_from('<6f', data, 15)
    lo, hi = np.array(box[0::2]), np.array(box[1::2])
    size = 4 if verts > 0xFFFF else 2
    with np.errstate(all='ignore'):          # на чужих смещениях числа — мусор: так и узнаётся, что смещение не то
        return _fmt_old_scan(data, path, tris, verts, lo, hi, size)


def _fmt_old_scan(data, path, tris, verts, lo, hi, size):
    for start in range(39, 39 + 512):
        end = start + tris * 3 * size + verts * 24
        if end > len(data):
            break
        idx = np.frombuffer(data, '<u4' if size == 4 else '<u2', tris * 3, start).astype(np.int64)
        tri = idx.reshape(-1, 3)
        flat = ((tri[:, 0] == tri[:, 1]) | (tri[:, 1] == tri[:, 2]) | (tri[:, 0] == tri[:, 2])).mean()
        if idx.max() >= verts or len(np.unique(idx)) < verts * 0.9 or flat > 0.01:
            continue
        vb = np.frombuffer(data, np.uint8, verts * 24, start + tris * 3 * size).reshape(verts, 24)
        pos = vb[:, 0:12].copy().view('<f4').reshape(verts, 3).astype(np.float64)
        uv = vb[:, 20:24].copy().view('<f2').reshape(verts, 2).astype(np.float64)
        if ((pos < lo - 1) | (pos > hi + 1)).any() or not np.isfinite(uv).all() or np.abs(uv).max() > 64:
            continue
        tail = data[end:].decode('utf-16-le', 'replace')
        return {'pos': pos, 'uv': uv, 'tri': idx.reshape(-1, 3), 'ranges': [(0, tris * 3)],
                'bones': np.zeros((verts, 4), np.int64), 'weights': np.zeros((verts, 4)), 'skinned': False, 'end': end,
                'mats': re.findall(r'[A-Za-z0-9_ /.\-]+\.mat', tail)}
    raise ValueError('%s: old fixed mesh version %d: layout not found' % (path, data[0]))


def fmt_mesh(data, path=''):
    """Неподвижная сетка: .fmt версии 9 — DOLm, после вершин — имена частей и пути материалов (UTF-16); версии 7 и 8 —
    fmt_old."""
    at = data.find(b'DOLm')
    if at < 0:
        if data[0] in (7, 8):
            return fmt_old(data, path)
        raise ValueError('%s: fixed mesh version %d not read yet' % (path, data[0]))
    m = geometry(data, at, None, path)
    tail = data[m['end']:].decode('utf-16-le', 'replace')
    m['mats'] = re.findall(r'[A-Za-z0-9_ /.\-]+\.mat', tail)
    return m


# ---------- текстовые файлы и сборка

COLOUR = re.compile(r'(_clr|colour|color|diffuse|albedo|_c_|_c\.|_basecolou?r)', re.I)


def transform(pos, W):
    return (np.concatenate([pos, np.ones((len(pos), 1))], 1) @ W)[:, :3]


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
        self.opacity = {}        # граф материала -> откуда он берёт непрозрачность (opacity_of)
        self.pairs = {}          # граф материала -> его параметры, где в одном файле две картинки рядом (pairs_of)
        self.old_clips = False   # читать и анимации прежних версий .ast (ast_directory): их просят эффекты ударов

    def say(self, depth, text):
        self.log('  ' * depth + text)

    def ao_info(self, path, _seen=None):
        """Сетка, скелет и навесные части .ao — с тем, что он наследует (extends). hide — {сетка .sm строчными: имена её
        частей, которые .ao прячет (hide_segments)}; ключ None — строка hide_segments до первой skin: все сетки блока."""
        _seen = _seen if _seen is not None else set()
        info = {'skins': [], 'skeleton': None, 'attach': [], 'fixed': None, 'shared': [], 'shape_mats': {}, 'hide': {}}
        if path.lower() in _seen:
            return info
        _seen.add(path.lower())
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
            for k in ('skins', 'skeleton', 'fixed', 'shared'):
                info[k] = info[k] or b[k]
            info['attach'] += b['attach']
            info['shape_mats'].update(b['shape_mats'])
            for sm, names in b['hide'].items():
                info['hide'].setdefault(sm, set()).update(names)
        # все сетки блока SkinMesh (у костяного змея их семь: руки, грудь, голова, шея, хвост); свои — вместо унаследованных
        skins = re.findall(r'\bskin\s*=\s*"([^"]+)"', t)
        if skins:
            info['skins'] = skins
        # подмена материала части сетки: «spineShape = "…/SULPHITERattlecagec.mat:0"» в блоке SkinMesh (свои — поверх
        # унаследованных): так разновидность одной модели получает свою текстуру
        block = re.search(r'\bSkinMesh\s*\{(.*?)\}', t, re.S)
        if block:
            for name, mat in re.findall(r'^\s*(\w+)\s*=\s*"([^"]+?\.mat)(?::\d+)?"', block.group(1), re.M):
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
        block = re.search(r'^AttachedAnimatedObject\s*\{(.*?)^\}', t, re.M | re.S)
        if block:
            for a in re.findall(r'attached_object\s*=\s*"([^"]+)"', block.group(1)):
                bone, _, obj = a.partition(' ')
                info['attach'].append((bone, obj.strip()))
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
        last, graphs = None, [g.get('parent', '') for g in j.get('graphinstances', [])]
        for g in graphs:
            last = self.opacity_of(g) or last
        if last == 'number' and hasattr(self.files, 'touch'):
            for g in graphs:         # в отпечаток петли графы идут, только когда меняют вид: остальным петлям они ничего нового
                self.files.touch(g)  # не говорят, а с лишней записью инструмент переснял бы их все
        return last == 'number'

    def opacity_of(self, graph):
        """Откуда граф берёт непрозрачность: 'number' — число, 'picture' — картинка или расчёт, None — не трогает."""
        if graph not in self.opacity:
            try:
                links = json.loads(getattr(self.files, 'files', self.files).text(graph)).get('links', [])
            except (KeyError, ValueError, UnicodeDecodeError):
                links = []
            kinds = {x['src'].get('type') for x in links
                     if x['dst'].get('type') == 'AlbedoColor' and 'w' in (x['dst'].get('swizzle') or 'xyzw')} - {'InputAlbedoColor'}
            self.opacity[graph] = ('number' if kinds <= {'ConstantPixel', 'ConstantFloat', 'One'} else 'picture') if kinds else None
        return self.opacity[graph]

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
    def _param_texture(j, name_re):
        """Первая текстура .dds (не из Art/particles) параметра графа, чьё имя подходит под name_re, или None."""
        for g in j.get('graphinstances', []):
            for cp in g.get('custom_parameters', []):
                if re.search(name_re, cp.get('name', ''), re.I):
                    for p in cp.get('parameters', []):
                        path = isinstance(p, dict) and p.get('path') or ''
                        if path.lower().endswith('.dds') and not path.lower().startswith('art/particles'):
                            return path
        return None

    def colour_texture(self, mat_path):
        """Цветная текстура материала или None (эффекты, шум, нет файла). По порядку: параметр графа Albedo… / Colour_TEX /
        Diffuse / BaseColour; файл с цветом по имени в textures; нет их — параметр с «colour» в имени (ColourSpecular_TEX
        графа 2ptSpecGloss: оружие Палача, колокол вороны)."""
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
        return self._param_texture(j, r'colou?r')

    def skeleton(self, path, anim=None, add=None):
        """Скелет .ast; anim — дорожки этой анимации (tracks), add — дорожки добавочного слоя (append_anim)."""
        d = self.files.get(path)
        r, al, base = ast_directory(d, self.old_clips)
        out = {'bones': r['bones'], 'parents': ast_parents(r['bones']), 'anims': al, 'tracks': None, 'anim': None,
               'add': None}
        if anim and al:
            u = self.files.oodle.unbundle(d[base:])
            a = next(x for x in al if x['name'] == anim)
            out['tracks'] = ast_tracks(u[a['off']:a['off'] + a['size']], len(r['bones']), 7 if r['ver'] == 9 else 8)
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
        out = []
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
                        'cutout': kind == 'cutout', 'from': src, 'depth': depth, 'glow': self.glow_of(mat), 'half': self.halved(mat)})
        return out

    def fixed_parts(self, fmt_path, W, depth=0):
        m = fmt_mesh(self.files.get(fmt_path), fmt_path)
        pos = transform(m['pos'], W) if W is not None else m['pos']
        self.say(depth, '%s: fixed mesh, %d vertices' % (fmt_path, len(pos)))
        return self.shapes(m, m['mats'], pos, fmt_path, depth)

    @staticmethod
    def follow(sk, info, body, parent_world, W_bind):
        """Кости навесной вещи, что встают по телу: из attachment_bones — по одноимённым костям тела (bone_key); кости, что висят
        прямо на корне вещи (физика: браслеты Бодаха), — на ближайшей из них так же, как в позе сборки. {номер: мировая
        матрица в осях вещи} или None — общих костей нет."""
        back = np.linalg.inv(parent_world) if parent_world is not None else np.eye(4)
        # кость вещи и кость тела — одна и та же, если имена равны без приставок aux_ / phys_ / phys_skinned_ и конца
        # _jntBnd: юбку Черночелюста тело ведёт костями aux_L_skirt_01…, у самой юбки они — phys_L_skirt_01_jntBnd…
        own = {}
        for i, b in enumerate(sk['bones']):
            own.setdefault(bone_key(b['name']), i)
        fixed = {own[bone_key(n)]: body[n] @ back for n in info['shared'] if bone_key(n) in own and n in body}
        if not fixed:
            return None
        par = sk['parents']
        anchors = list(fixed)
        at = np.array([W_bind[j][3, :3] for j in anchors])
        for i in range(len(sk['bones'])):
            if i in fixed or par[i] < 0 or par[par[i]] >= 0:
                continue                 # корень вещи и кости глубже второго уровня строятся от родителя
            j = anchors[int(np.argmin(((at - W_bind[i][3, :3]) ** 2).sum(1)))]
            fixed[i] = W_bind[i] @ np.linalg.inv(W_bind[j]) @ fixed[j]
        return fixed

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
                return self.fixed_parts(info['fixed'], parent_world, depth)
            self.say(depth, '%s: no skin mesh — skipped' % ao_path)
            self.notes.append(('no-mesh', ao_path))
            return out
        sk = None
        W_bind = W_pose = None
        if info['skeleton']:
            sk0 = self.skeleton(info['skeleton'])
            names = [x['name'] for x in sk0['anims']]
            a = anim if anim in names else (pick or idle_name)(sk0['anims'], info)
            try:
                sk = self.skeleton(info['skeleton'], a, self.append if depth == 0 else None) if a else sk0
            except (ValueError, StopIteration, struct.error) as e:
                self.say(depth, '%s: animation %s not read (%s) — bind pose' % (ao_path, a, e))
                self.notes.append(('anim-not-read', ao_path, a, str(e)))
                sk, a = sk0, None
            W_bind = world(sk)
            fixed = self.follow(sk, info, body, parent_world, W_bind) if body and info['shared'] else None
            if fixed:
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
            out += self.shapes(m, shape_mat, pos, sm, depth)
        used = set()
        for bone, obj in list(info['attach']) + list(extra):
            if sk is None:
                continue
            if bone in used and (bone, obj) in extra:
                self.say(depth, '  %s: bone %s already holds an attachment — skipped' % (obj, bone))
                continue
            names = [b['name'] for b in sk['bones']]
            if bone == '<root>':
                bone = names[0]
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
            Wp = glob[names.index(bone)]
            try:
                got = self.held_parts(obj, Wp, depth + 1, dict(zip(names, glob)))
                if depth == 0:
                    for p in got:
                        p['attach'] = (bone, obj)       # вещь верхнего уровня: кость и объект (для кадра по телу)
                out += got
            except (KeyError, ValueError, AttributeError, struct.error) as e:
                self.say(depth, '  attachment %s failed: %s' % (obj, e))
                self.notes.append(('attach-failed', obj, str(e)))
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
