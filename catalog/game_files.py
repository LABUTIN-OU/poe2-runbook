# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Файлы установленной игры по пути — только чтение, ничего не качается (инструмент сборки каталога, машина автора).

Пакеты игры (Bundles2): индекс _.index.bin — список пакетов и записи файлов (хэш пути, пакет, смещение, размер); полные
текстуры — в Bundles2/HighQ, их индекс _.index.high.bin того же вида. Путь ищется по хэшу (murmur64a пути строчными
буквами, как у игры с PoE 3.21.2): имена путей из индекса не читаются — так индекс встаёт за секунды и не держит в
памяти миллионы строк. Пакет — заголовок и блоки Oodle; Oodle — из oo2core_8_win64.dll другой установленной игры
(у самой PoE 2 он вшит в программу): путь — OODLE или параметр.

    files = Files()                     # папка игры Steam по умолчанию
    files.get('Metadata/Monsters/…/X.ao')      # байты
    files.text(path), files.image(path)        # текст (UTF-16 / UTF-8), текстура как картинка Pillow
"""
import ctypes
import io
import struct
from collections import OrderedDict
from pathlib import Path

import numpy as np

GAME = Path(r'C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2')
OODLE = Path(r'C:\Program Files (x86)\Steam\steamapps\common\XCOM-Chimera-Squad\Binaries\Win64\oo2core_8_win64.dll')
KEEP = 512                  # сколько распакованных блоков держать (блок — 256 КБ): соседние мелкие файлы лежат в одном
REC = np.dtype([('h', '<u8'), ('b', '<u4'), ('o', '<u4'), ('s', '<u4')])
# форматы DXGI с sRGB, которые Pillow не открывает, -> те же биты как UNORM (числа остаются в sRGB — так и нужно картинке)
SRGB = {72: 71, 75: 74, 78: 77, 99: 98, 29: 28, 91: 87, 93: 88}


class Oodle:
    """Распаковка блоков Oodle через библиотеку oo2core (ctypes)."""

    def __init__(self, dll=OODLE):
        self.lib = ctypes.WinDLL(str(dll))
        f = self.lib.OodleLZ_Decompress
        f.restype = ctypes.c_ssize_t
        f.argtypes = [ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_int, ctypes.c_int,
                      ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                      ctypes.c_ssize_t, ctypes.c_int]
        self.dec = f

    def unbundle(self, data):
        """Пакет (заголовок + блоки Oodle) -> его распакованные байты."""
        (_usize, _total, head) = struct.unpack_from('<III', data, 0)
        (_enc, _unk, usize, _tps, count, gran) = struct.unpack_from('<IIQQII', data, 12)
        if head != 48 + 4 * count:
            raise ValueError('not a bundle header (head %d, blocks %d)' % (head, count))
        sizes = struct.unpack_from('<%dI' % count, data, 60)
        off = 60 + 4 * count
        out = ctypes.create_string_buffer(usize + 64)
        pos = 0
        for i, cs in enumerate(sizes):
            raw = gran if i < count - 1 else usize - gran * (count - 1)
            src = ctypes.create_string_buffer(bytes(data[off:off + cs]), cs)
            n = self.dec(src, cs, ctypes.byref(out, pos), raw, 1, 0, 0, None, 0, None, None, None, 0, 3)
            if n != raw:
                raise ValueError('block %d: %d of %d bytes' % (i, n, raw))
            off += cs
            pos += raw
        return out.raw[:usize]

    def block(self, data, size):
        """Один блок Oodle -> его size байт."""
        out = ctypes.create_string_buffer(size + 64)
        n = self.dec(ctypes.create_string_buffer(data, len(data)), len(data), out, size, 1, 0, 0, None, 0, None, None, None, 0, 3)
        if n != size:
            raise ValueError('block: %d of %d bytes' % (n, size))
        return ctypes.string_at(out, size)


def murmur64a(data, seed=0x1337B33F):
    """Хэш пути файла игры (MurmurHash64A с зерном игры)."""
    m, r, mask = 0xC6A4A7935BD1E995, 47, (1 << 64) - 1
    h = (seed ^ (len(data) * m)) & mask
    n = len(data) // 8
    for i in range(n):
        k = int.from_bytes(data[i * 8:i * 8 + 8], 'little')
        k = (k * m) & mask
        k ^= k >> r
        k = (k * m) & mask
        h ^= k
        h = (h * m) & mask
    tail = data[n * 8:]
    if tail:
        for j in range(len(tail) - 1, -1, -1):
            h ^= tail[j] << (8 * j)
        h = (h * m) & mask
    h ^= h >> r
    h = (h * m) & mask
    h ^= h >> r
    return h


def path_hash(path):
    return murmur64a(path.replace('\\', '/').replace('//', '/').lower().encode('utf-8'))      # в файлах игры бывает и «graphs//имя»


def read_index(raw):
    """Распакованный индекс -> (имена пакетов, записи файлов по возрастанию хэша: numpy REC)."""
    off = 0
    (nb,) = struct.unpack_from('<I', raw, off)
    off += 4
    names = []
    for _ in range(nb):
        (ln,) = struct.unpack_from('<I', raw, off)
        off += 4
        names.append(raw[off:off + ln].decode('utf-8'))
        off += ln + 4               # имя и размер распакованного пакета
    (nf,) = struct.unpack_from('<I', raw, off)
    off += 4
    recs = np.frombuffer(raw, REC, nf, off).copy()
    recs.sort(order='h')
    return names, recs


class Files:
    """Файлы установленной игры по пути: основной индекс и индекс полных текстур (HighQ)."""

    def __init__(self, game=GAME, oodle=OODLE):
        self.dir = Path(game) / 'Bundles2'
        if not (self.dir / '_.index.bin').is_file():
            raise FileNotFoundError('нет пакетов игры: %s' % self.dir)
        self.oodle = Oodle(oodle)
        self.main = read_index(self.oodle.unbundle((self.dir / '_.index.bin').read_bytes()))
        high = self.dir / '_.index.high.bin'
        self.high = read_index(self.oodle.unbundle(high.read_bytes())) if high.is_file() else ([], np.zeros(0, REC))
        self.cache = OrderedDict()   # (пакет, номер блока) -> распакованный блок
        self.heads = {}              # пакет -> (файл, распакованный размер, размер блока, где в файле начинается каждый блок)
        self.keys = {}               # хэши каждого индекса подряд: поиск прямо по полю записей копирует его целиком

    def stamp(self):
        """Размер и время записи индекса пакетов — по ним видно, та ли это установка игры."""
        st = (self.dir / '_.index.bin').stat()
        return {'size': st.st_size, 'mtime': int(st.st_mtime)}

    def _find(self, index, h):
        names, recs = index
        if id(recs) not in self.keys:
            self.keys[id(recs)] = np.ascontiguousarray(recs['h'])
        i = int(np.searchsorted(self.keys[id(recs)], np.uint64(h)))
        if i < len(recs) and int(recs['h'][i]) == h:
            r = recs[i]
            return names[int(r['b'])], int(r['o']), int(r['s'])
        return None

    def _head(self, name):
        if name not in self.heads:
            path = self.dir / (name + '.bundle.bin')
            with open(path, 'rb') as f:
                first = f.read(60)
                (_usize, _total, head) = struct.unpack_from('<III', first, 0)
                (_enc, _unk, usize, _tps, count, gran) = struct.unpack_from('<IIQQII', first, 12)
                if head != 48 + 4 * count:
                    raise ValueError('not a bundle header (head %d, blocks %d)' % (head, count))
                sizes = struct.unpack('<%dI' % count, f.read(4 * count))
            self.heads[name] = path, usize, gran, [60 + 4 * count + int(x) for x in np.cumsum((0,) + sizes, dtype=np.int64)]
        return self.heads[name]

    def _part(self, name, o, s):
        """Байты распакованного пакета с места o, s штук. Распаковываются только блоки, где они лежат: пакет бывает больше
        100 МБ, а файл в нём — в несколько КБ. Держатся крайние блоки запроса: в них лежат и соседние файлы."""
        path, usize, gran, at = self._head(name)
        end = min(o + s, usize)
        if o >= end:
            return b''
        first, last, parts, f = o // gran, (end - 1) // gran, [], None
        try:
            for i in range(first, last + 1):
                part = self.cache.get((name, i))
                if part is None:
                    f = f or open(path, 'rb')
                    f.seek(at[i])
                    part = self.oodle.block(f.read(at[i + 1] - at[i]), min(gran, usize - gran * i))
                    if i in (first, last):
                        self.cache[name, i] = part
                        while len(self.cache) > KEEP:
                            self.cache.popitem(last=False)
                else:
                    self.cache.move_to_end((name, i))
                parts.append(part)
        finally:
            if f:
                f.close()
        parts[-1] = parts[-1][:end - last * gran]
        parts[0] = parts[0][o - first * gran:]
        return b''.join(parts)

    def has(self, path):
        h = path_hash(path)
        return self._find(self.main, h) is not None or self._find(self.high, h) is not None

    def get(self, path, high_first=False):
        """Байты файла игры; полная текстура — из HighQ, если её там просят первой. Нет файла — KeyError."""
        h = path_hash(path)
        order = (self.high, self.main) if high_first else (self.main, self.high)
        for index in order:
            got = self._find(index, h)
            if got:
                return self._part(*got)
        raise KeyError(path)

    def text(self, path):
        """Текстовый файл игры: UTF-16 (с меткой или без) или UTF-8."""
        raw = self.get(path)
        if raw[:2] == b'\xff\xfe':
            return raw[2:].decode('utf-16-le')
        if len(raw) > 1 and raw[1] == 0:
            return raw.decode('utf-16-le')
        if raw[:3] == b'\xef\xbb\xbf':
            raw = raw[3:]
        return raw.decode('utf-8')

    def dds(self, path):
        """Текстура (.dds) байтами: полная — из HighQ, нет её — малая из заголовка (.header) основного индекса."""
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
        """Текстура (.dds) как картинка Pillow."""
        return open_dds(self.dds(path))


def open_dds(raw):
    from PIL import Image
    if raw[84:88] == b'DX10':
        fmt = int.from_bytes(raw[128:132], 'little')
        if fmt in SRGB:
            raw = raw[:128] + SRGB[fmt].to_bytes(4, 'little') + raw[132:]
    return Image.open(io.BytesIO(raw))
