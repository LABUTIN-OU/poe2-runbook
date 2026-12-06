# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверка подписи при сборке (packaging/signing.py) — только во временных папках, без сети и без хранилищ
сертификатов Windows: пробный сертификат делает openssl (из PATH или Git для Windows), крошечные exe — csc.exe из
.NET Framework, подписывает signtool.exe из Windows SDK; нет чего-то из этого — те проверки пропускаются.
Отметку времени здесь не ставят (это сеть): адрес службы попадает в описание подписи, и проверка обязана сказать
«no time stamp». Настоящая подпись с отметкой — пробная сборка build.py --sign на пробном сертификате.

Запуск (из папки проекта): python -X utf8 -m unittest discover -s packaging -p "test_*.py"
(не «-m unittest packaging.test_signing»: имя packaging занято одноимённым пакетом Python)
"""
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import signing  # noqa: E402


def find_openssl():
    found = shutil.which('openssl')
    if found:
        return found
    git = shutil.which('git')
    roots = ([Path(git).resolve().parent.parent] if git else []) + [Path(os.environ.get('ProgramFiles', '')) / 'Git']
    for root in roots:
        for rel in ('mingw64/bin/openssl.exe', 'usr/bin/openssl.exe'):
            if (root / rel).is_file():
                return str(root / rel)
    return None


def find_signtool():
    kits = Path(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')) / 'Windows Kits' / '10' / 'bin'
    found = sorted(kits.glob('10.*/x64/signtool.exe'), key=lambda p: [int(x) for x in p.parent.parent.name.split('.')])
    return str(found[-1]) if found else shutil.which('signtool')


OPENSSL, SIGNTOOL = find_openssl(), find_signtool()
CSC = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Microsoft.NET' / 'Framework64' / 'v4.0.30319' / 'csc.exe'
ISCC = next((p for p in (Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Inno Setup 6' / 'ISCC.exe',
                         Path(os.environ.get('ProgramFiles(x86)', '')) / 'Inno Setup 6' / 'ISCC.exe',
                         Path(os.environ.get('ProgramFiles', '')) / 'Inno Setup 6' / 'ISCC.exe') if p.is_file()), None)
TOOLS = sys.platform == 'win32' and OPENSSL and SIGNTOOL and CSC.is_file()


def settings(folder, **fields):
    """Файл настройки в folder; поля по умолчанию — рабочие (программа подписи — сам python, он точно есть)."""
    cfg = {'command': [sys.executable, '-c', 'pass', '{timestamp}', '{file}'], 'timestamp': 'http://ts.example.org',
           'publisher': 'Somebody'}
    cfg.update(fields)
    cfg = {k: v for k, v in cfg.items() if v is not None}
    path = Path(folder) / 'signing.json'
    path.write_text(json.dumps(cfg), encoding='utf-8')
    return path


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def refused(self, words, **fields):
        with self.assertRaises(signing.SignError) as e:
            signing.load(settings(self.dir, **fields))
        self.assertIn(words, str(e.exception))

    def test_good_settings(self):
        cfg = signing.load(settings(self.dir))
        self.assertEqual(cfg['publisher'], 'Somebody')
        self.assertIsNone(cfg['test'])
        self.assertEqual(cfg['path'], str((self.dir / 'signing.json').resolve()))

    def test_what_is_refused(self):
        with self.assertRaises(signing.SignError):
            signing.load(self.dir / 'none.json')
        (self.dir / 'bad.json').write_text('{', encoding='utf-8')
        with self.assertRaises(signing.SignError):
            signing.load(self.dir / 'bad.json')
        self.refused('unknown fields password', password='x')
        self.refused('"command" must be', command='signtool sign {file} {timestamp}')
        self.refused('"command" must be', command=[])
        self.refused('no {file}', command=[sys.executable, '{timestamp}'])
        self.refused('no {timestamp}', command=[sys.executable, '{file}'])
        self.refused('"timestamp" must be', timestamp='timestamp.example.org')
        self.refused('"timestamp" must be', timestamp=None)
        self.refused('"publisher" must be', publisher=' ')
        self.refused('signing program not found', command=[str(self.dir / 'nope.exe'), '{timestamp}', '{file}'])
        self.refused('test certificate', test_certificate='nope.cer')

    def test_command_puts_file_and_timestamp_once(self):
        cfg = signing.load(settings(self.dir, command=[sys.executable, '/tr', '{timestamp}', '/x:{file}', '{file}']))
        odd = Path(r'C:\a {timestamp} b\x.exe')
        self.assertEqual(signing.command(cfg, odd),
                         [sys.executable, '/tr', 'http://ts.example.org', '/x:' + str(odd), str(odd)])

    def test_test_certificate_thumbprint_pem_and_der(self):
        der = bytes([0x30, 0x03, 0x02, 0x01, 0x01])
        (self.dir / 'a.cer').write_bytes(der)
        import base64
        (self.dir / 'b.cer').write_text('-----BEGIN CERTIFICATE-----\n%s\n-----END CERTIFICATE-----\n'
                                        % base64.b64encode(der).decode(), encoding='ascii')
        self.assertEqual(signing.thumbprint(self.dir / 'a.cer'), signing.thumbprint(self.dir / 'b.cer'))
        cfg = signing.load(settings(self.dir, test_certificate='a.cer'))       # путь — от папки настройки
        self.assertEqual(cfg['test'], signing.thumbprint(self.dir / 'a.cer'))
        (self.dir / 'c.cer').write_text('not a certificate', encoding='ascii')
        with self.assertRaises(signing.SignError):
            signing.thumbprint(self.dir / 'c.cer')

    def test_inno_tool_quotes_for_inno(self):
        s = signing.inno_tool(self.dir / 'a$b' / 'signing.json')
        self.assertTrue(s.startswith('/Srunbook=$q'))
        self.assertTrue(s.endswith('$q $f'))
        self.assertIn('a$$b', s)
        self.assertNotIn('"', s)


class JudgeTest(unittest.TestCase):
    CFG = {'publisher': 'LABUTIN OÜ', 'test': None}
    GOOD = {'status': 'Valid', 'message': '', 'name': 'LABUTIN OÜ', 'thumbprint': 'AB', 'stamped': True}

    def judge(self, cfg=None, **info):
        return signing.judge(dict(self.CFG, **(cfg or {})), dict(self.GOOD, **info))

    def test_good(self):
        self.assertIsNone(self.judge())

    def test_refusals(self):
        self.assertEqual(self.judge(status='NotSigned'), 'not signed')
        self.assertIn('changed after', self.judge(status='HashMismatch'))
        self.assertIn('does not accept', self.judge(status='UnknownError', message='untrusted root'))
        self.assertIn('does not accept', self.judge(status='NotTrusted'))
        self.assertIn('expect "LABUTIN OÜ"', self.judge(name='Somebody Else'))
        self.assertEqual(self.judge(stamped=False), 'no time stamp')

    def test_test_certificate_only_when_it_signed(self):
        test = {'test': 'AB'}
        self.assertIsNone(self.judge(test, status='UnknownError', thumbprint='ab'))
        self.assertIn('does not accept', self.judge(test, status='UnknownError', thumbprint='CD'))
        self.assertIn('changed after', self.judge(test, status='HashMismatch'))   # порча — порча и для пробного


@unittest.skipUnless(TOOLS, 'нужны Windows, openssl, signtool.exe (Windows SDK) и csc.exe')
class SignTest(unittest.TestCase):
    """Настоящая подпись пробным сертификатом (без отметки времени — без сети)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = cls.root = Path(cls.tmp.name)
        key, pem, pfx, cer = root / 'k.pem', root / 'c.pem', root / 't.pfx', root / 't.cer'
        ssl = lambda *a: subprocess.run([OPENSSL] + [str(x) for x in a], check=True, capture_output=True)  # noqa: E731
        ssl('req', '-x509', '-newkey', 'rsa:2048', '-sha256', '-days', '2', '-nodes', '-keyout', key, '-out', pem,
            '-subj', '/CN=Signing Test', '-addext', 'extendedKeyUsage=codeSigning')
        pw = secrets.token_hex(8)
        ssl('pkcs12', '-export', '-out', pfx, '-inkey', key, '-in', pem, '-passout', 'pass:' + pw)
        ssl('x509', '-in', pem, '-outform', 'DER', '-out', cer)
        key.unlink()
        # {timestamp} — в описании подписи (/d): отметки времени не будет, и проверка должна это сказать
        cls.cfg_path = settings(root, command=[SIGNTOOL, 'sign', '/q', '/fd', 'SHA256', '/f', str(pfx), '/p', pw,
                                               '/d', '{timestamp}', '{file}'],
                                publisher='Signing Test', test_certificate='t.cer')
        cls.cfg = signing.load(cls.cfg_path)
        src = root / 'tiny.cs'
        src.write_text('class P { static void Main() { } }', encoding='utf-8')
        cls.exe = root / 'tiny.exe'
        subprocess.run([str(CSC), '/nologo', '/out:' + str(cls.exe), str(src)], check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def copy(self, name):
        dst = self.root / name
        shutil.copyfile(self.exe, dst)
        return dst

    def test_signs_then_refuses_without_time_stamp(self):
        f = self.copy('a.exe')
        self.assertEqual(signing.report([f])[0]['status'], 'NotSigned')
        with self.assertRaises(signing.SignError) as e:
            signing.sign(self.cfg, f)
        self.assertIn('no time stamp', str(e.exception))
        info = signing.report([f])[0]
        self.assertEqual((info['status'], info['name'], info['thumbprint']), ('UnknownError', 'Signing Test', self.cfg['test']))
        data = bytearray(f.read_bytes())          # испорченная после подписи копия
        data[300] ^= 0xFF
        bad = self.root / 'bad.exe'
        bad.write_bytes(bytes(data))
        self.assertIn('changed after', signing.judge(self.cfg, signing.report([bad])[0]))

    def test_failed_signing_program_stops(self):
        cfg = dict(self.cfg, command=[sys.executable, '-c', 'import sys; sys.exit(3)', '{timestamp}', '{file}'])
        with self.assertRaises(signing.SignError) as e:
            signing.sign(cfg, self.copy('b.exe'))
        self.assertIn('code 3', str(e.exception))

    def test_app_folder_leaves_signed_by_makers(self):
        app = self.root / 'app'
        (app / 'lib').mkdir(parents=True)
        shutil.copyfile(self.exe, app / 'Main.exe')
        shutil.copyfile(self.exe, app / 'lib' / 'theirs.dll')
        maker = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'System32' / 'kernel32.dll'
        shutil.copyfile(maker, app / 'lib' / 'signed.dll')     # подписан автором: трогать нельзя
        before = (app / 'lib' / 'signed.dll').read_bytes()
        with self.assertRaises(signing.SignError):              # без отметки времени — стоп, но подписать успело
            signing.sign_app(self.cfg, app, 'Main.exe')
        got = {Path(i['file']).name: i for i in signing.report(signing.binaries(app))}
        self.assertEqual(got['Main.exe']['name'], 'Signing Test')
        self.assertEqual(got['theirs.dll']['name'], 'Signing Test')
        self.assertEqual((app / 'lib' / 'signed.dll').read_bytes(), before)

    def test_inno_signs_setup_and_uninstaller(self):
        """Пробный установщик (свой AppId, ничего не ставится): Inno Setup зовёт signing.py для деинсталлятора и
        установщика, оба записаны; без отметки времени — сборка установщика стоит, и запись говорит почему."""
        if not ISCC:
            self.skipTest('нужен Inno Setup 6')
        iss = self.root / 'probe.iss'
        iss.write_text(PROBE_ISS, encoding='utf-8')
        trail = self.root / 'signed.jsonl'
        env = dict(os.environ, **{signing.RECORD: str(trail)})
        done = subprocess.run([str(ISCC), '/Q', '/DSign=1', '/DOutDir=' + str(self.root), '/DExe=' + str(self.exe),
                               signing.inno_tool(self.cfg_path), str(iss)], env=env, capture_output=True)
        self.assertNotEqual(done.returncode, 0)                 # отметки нет — подпись не принята
        seen = signing.record(trail)
        self.assertTrue(seen)
        self.assertTrue(all('no time stamp' in r['problem'] for r in seen))


PROBE_ISS = r'''
[Setup]
AppId={{3E9A7C41-6D2B-4F8E-A1C5-9B7D2E4F6A13}
AppName=PoE2 Runbook signing probe
AppVersion=0.0.0.1
DefaultDirName={autopf}\PoE2 Runbook signing probe
PrivilegesRequired=lowest
OutputDir={#OutDir}
OutputBaseFilename=probe-setup
#ifdef Sign
SignTool=runbook
SignedUninstaller=yes
#endif

[Files]
Source: "{#Exe}"; DestDir: "{app}"
'''


if __name__ == '__main__':
    unittest.main()
