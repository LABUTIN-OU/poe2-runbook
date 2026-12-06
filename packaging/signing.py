# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Подпись программы при сборке (Authenticode) — необязательный шаг packaging/build.py.

Выключена, пока сборку не запустили с ключом --sign:
    packaging\\.venv\\Scripts\\python.exe packaging\\build.py --sign [<файл настройки>]
Настройка лежит ВНЕ проекта — по умолчанию %USERPROFILE%\\.poe2runbook\\signing.json (рядом с ключом подписи
обновлений, release/publish.py); в проекте нет ни паролей, ни путей к ключам:
    {"command":   ["<программа подписи>", "<параметр>", …, "{timestamp}", …, "{file}"],
     "timestamp": "<адрес службы отметок времени, RFC 3161>",
     "publisher": "<имя владельца сертификата — так его покажет Windows>"}
command   — программа подписи и её параметры, по одному в элементе списка (пути с пробелами — без кавычек);
            {file} заменяется путём подписываемого файла, {timestamp} — адресом из "timestamp".
timestamp — служба отметок времени: подпись с отметкой верна и после конца срока сертификата (сертификат Azure
            Artifact Signing живёт три дня — без отметки подпись умерла бы вместе с ним).
publisher — чьё имя должно стоять в подписи (CN сертификата). Другое имя — сборка стоит: пробный или чужой
            сертификат не подпишет выпуск по ошибке.
test_certificate — только для пробы: файл .cer самодельного сертификата. Windows ему не доверяет, и проверка
            принимает такую подпись, только если подписал именно он. В настоящей настройке этого поля нет.

"command" для разных способов (пути — свои; signtool.exe — из Windows SDK):
  Azure Artifact Signing: ["…\\signtool.exe", "sign", "/fd", "SHA256", "/tr", "{timestamp}", "/td", "SHA256",
                           "/dlib", "…\\Azure.CodeSigning.Dlib.dll", "/dmdf", "…\\metadata.json", "{file}"]
                          timestamp http://timestamp.acs.microsoft.com; перед сборкой — az login
  Certum (SimplySign) или сертификат на токене:
                          ["…\\signtool.exe", "sign", "/sha1", "<отпечаток сертификата>", "/fd", "SHA256",
                           "/tr", "{timestamp}", "/td", "SHA256", "{file}"]
                          timestamp своего центра (Certum: http://time.certum.pl); перед сборкой — вход в SimplySign
                          Desktop или токен в разъёме

Что подписывается: PoE2Runbook.exe и каждый исполняемый файл в папке программы (.exe, .dll, .pyd), у которого
подписи нет совсем, — чужие файлы из пакетов Python: Smart App Control проверяет каждый загружаемый файл, и
неподписанная библиотека остановила бы подписанную программу. Подписанное своими авторами (Python, Microsoft) не
трогается. Установщик и деинсталлятор подписывает Inno Setup, вызывая этот же файл (SignTool в PoE2Runbook.iss;
build.py определяет эту программу подписи ключом /S):  python signing.py <файл настройки> <файл>.
После подписи — проверка (Get-AuthenticodeSignature): подпись цела, Windows доверяет сертификату (или это пробный
сертификат из настройки), имя — publisher, есть отметка времени. Иначе — ошибка, и сборка стоит.

Тесты: python -X utf8 -m unittest discover -s packaging -p "test_*.py"
"""
import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT = Path(os.environ.get('USERPROFILE') or Path.home()) / '.poe2runbook' / 'signing.json'
FIELDS = {'command', 'timestamp', 'publisher', 'test_certificate'}
BINARIES = {'.exe', '.dll', '.pyd'}
TOOL = 'runbook'                  # имя программы подписи для Inno Setup: SignTool=runbook в PoE2Runbook.iss
RECORD = 'RUNBOOK_SIGN_RECORD'    # переменная окружения: файл, куда main() пишет, что подписано (build.py читает его
                                  # после Inno Setup — так видно, что деинсталлятор тоже подписан)
SIGN_TIMEOUT = 900                # облачная подпись может ждать сеть; дольше — считаем, что программа подписи зависла


class SignError(Exception):
    pass


def load(path):
    """Настройка подписи из файла (что в нём — в описании модуля). Ответ — {command, timestamp, publisher, test, path};
    test — отпечаток пробного сертификата или None. Ошибка в настройке — SignError: сборка стоит до PyInstaller."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        raise SignError('no signing settings file %s' % path)
    except (OSError, ValueError) as e:
        raise SignError('signing settings %s cannot be read: %s' % (path, e))
    if not isinstance(raw, dict):
        raise SignError('signing settings %s: expected a JSON object' % path)
    unknown = sorted(set(raw) - FIELDS)
    if unknown:
        raise SignError('signing settings %s: unknown fields %s' % (path, ', '.join(unknown)))
    cmd = raw.get('command')
    if not (isinstance(cmd, list) and cmd and all(isinstance(a, str) and a for a in cmd)):
        raise SignError('"command" must be a list of non-empty strings: the signing program, then its parameters')
    if not any('{file}' in a for a in cmd[1:]):
        raise SignError('"command" has no {file}: the place of the file to sign')
    if not any('{timestamp}' in a for a in cmd[1:]):
        raise SignError('"command" has no {timestamp}: a signature without a time stamp dies with its certificate')
    stamp = raw.get('timestamp')
    if not (isinstance(stamp, str) and re.fullmatch(r'https?://[^\s"]+', stamp)):
        raise SignError('"timestamp" must be the http(s) address of a time-stamp service (RFC 3161)')
    who = raw.get('publisher')
    if not (isinstance(who, str) and who.strip()):
        raise SignError('"publisher" must be the name in the certificate, as Windows shows it')
    if not (Path(cmd[0]).is_file() or shutil.which(cmd[0])):
        raise SignError('signing program not found: %s' % cmd[0])
    test = raw.get('test_certificate')
    if test is not None:
        if not (isinstance(test, str) and test):
            raise SignError('"test_certificate" must be the path of a .cer file')
        test = Path(test) if Path(test).is_absolute() else path.parent / test
        test = thumbprint(test)
    return {'command': list(cmd), 'timestamp': stamp, 'publisher': who.strip(), 'test': test,
            'path': str(path.resolve())}


def thumbprint(cer):
    """Отпечаток сертификата (SHA-1 его DER, как его показывает Windows) из файла .cer — DER или PEM."""
    try:
        data = Path(cer).read_bytes()
    except OSError as e:
        raise SignError('test certificate %s cannot be read: %s' % (cer, e))
    pem = re.search(rb'-----BEGIN CERTIFICATE-----(.+?)-----END CERTIFICATE-----', data, re.S)
    if pem:
        data = base64.b64decode(b''.join(pem.group(1).split()))
    if data[:1] != b'\x30':
        raise SignError('test certificate %s is not a certificate (.cer, DER or PEM)' % cer)
    return hashlib.sha1(data).hexdigest().upper()


def command(cfg, file):
    """Команда подписи одного файла: {file} и {timestamp} подставлены (за один проход — путь не подставляется дважды)."""
    put = {'file': str(file), 'timestamp': cfg['timestamp']}
    return [re.sub(r'\{(file|timestamp)\}', lambda m: put[m.group(1)], a) for a in cfg['command']]


# Сведения о подписи файлов — от самой Windows (WinVerifyTrust через Get-AuthenticodeSignature); пути — в переменной
# окружения, по одному в строке (никаких кавычек в команде), ответ — JSON в UTF-8.
REPORT_PS = r'''
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$simple = [System.Security.Cryptography.X509Certificates.X509NameType]::SimpleName
$out = foreach ($p in ($env:RUNBOOK_SIGN_FILES -split "`n")) {
  if (-not $p) { continue }
  $s = Get-AuthenticodeSignature -LiteralPath $p
  $c = $s.SignerCertificate
  [ordered]@{
    file = $p
    status = [string]$s.Status
    message = [string]$s.StatusMessage
    name = $(if ($c) { $c.GetNameInfo($simple, $false) } else { '' })
    thumbprint = $(if ($c) { $c.Thumbprint } else { '' })
    stamped = [bool]$s.TimeStamperCertificate
  }
}
ConvertTo-Json -InputObject @($out) -Compress
'''


def report(files):
    """Подписи файлов глазами Windows: [{file, status, message, name, thumbprint, stamped}] в порядке files.
    status — Valid, NotSigned, HashMismatch (файл изменён после подписи), UnknownError (например, корень цепочки
    не доверен) и т. п.; name — имя владельца сертификата (CN); stamped — есть отметка времени."""
    files = [str(Path(f).resolve()) for f in files]
    if len(files) > 100:              # пути идут через переменную окружения: её размер ограничен (32 767 знаков)
        return report(files[:100]) + report(files[100:])
    if not files:
        return []
    script = base64.b64encode(REPORT_PS.encode('utf-16-le')).decode('ascii')
    try:
        done = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', script],
                              capture_output=True, timeout=300, env=dict(os.environ, RUNBOOK_SIGN_FILES='\n'.join(files)))
    except (OSError, subprocess.TimeoutExpired) as e:
        raise SignError('signature check could not run: %s' % e)
    if done.returncode != 0:
        raise SignError('signature check failed: %s' % done.stderr.decode('oem', 'replace').strip()[:600])
    try:
        got = json.loads(done.stdout.decode('utf-8-sig'))
    except ValueError:
        raise SignError('signature check gave no answer: %r' % done.stdout[:200])
    if not (isinstance(got, list) and len(got) == len(files)):
        raise SignError('signature check answered for %s files of %d' % (len(got) if isinstance(got, list) else '?',
                                                                         len(files)))
    return got


def judge(cfg, info):
    """Что не так с подписью файла (None — всё верно): подпись цела, Windows доверяет сертификату или это пробный
    сертификат настройки (Windows его не знает — «UnknownError», но подписал именно он), имя — publisher, есть
    отметка времени."""
    status = info.get('status')
    if status == 'NotSigned':
        return 'not signed'
    if status == 'HashMismatch':
        return 'the file was changed after it was signed'
    if status != 'Valid':
        test = cfg.get('test')
        if not (test and status == 'UnknownError' and (info.get('thumbprint') or '').upper() == test):
            return 'Windows does not accept the signature: %s %s' % (status, (info.get('message') or '').strip())
    if info.get('name') != cfg['publisher']:
        return 'signed by "%s", but the settings expect "%s"' % (info.get('name'), cfg['publisher'])
    if not info.get('stamped'):
        return 'no time stamp'
    return None


def check(cfg, files):
    """Проверить подписи файлов (judge). Ответ — их сведения (report); что-то не так — SignError со всеми файлами."""
    infos = report(files)
    bad = [(i, judge(cfg, i)) for i in infos]
    bad = ['%s: %s' % (Path(i['file']).name, why) for i, why in bad if why]
    if bad:
        raise SignError('; '.join(bad))
    return infos


def sign(cfg, file, verify=True):
    """Подписать один файл командой настройки; verify — сразу проверить (check). Ответ — сведения о подписи или None."""
    file = Path(file).resolve()
    if not file.is_file():
        raise SignError('no file to sign: %s' % file)
    print('== signing %s' % file.name, flush=True)
    try:
        done = subprocess.run(command(cfg, file), timeout=SIGN_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise SignError('the signing program failed on %s: %s' % (file.name, e))
    if done.returncode != 0:
        raise SignError('the signing program ended with code %d on %s' % (done.returncode, file.name))
    return check(cfg, [file])[0] if verify else None


def binaries(folder):
    """Исполняемые файлы папки (.exe, .dll, .pyd), по порядку."""
    return sorted(p for p in Path(folder).rglob('*') if p.is_file() and p.suffix.lower() in BINARIES)


def sign_app(cfg, app, exe):
    """Подписать папку программы: exe — всегда, остальные исполняемые файлы — те, у кого подписи нет совсем (чужие
    библиотеки); подписанное авторами не трогается. Потом — проверка всех подписанных. Ответ — (подписанные файлы,
    строки о чужих файлах с подписью, которую Windows не принимает: их не подписываем, но говорим)."""
    app, exe = Path(app).resolve(), (Path(app) / exe).resolve()
    if not exe.is_file():
        raise SignError('no program file %s' % exe)
    todo, odd = [exe], []
    for info in report(binaries(app)):
        f = Path(info['file'])
        if f == exe:
            continue
        if info['status'] == 'NotSigned':
            todo.append(f)
        elif info['status'] != 'Valid':
            odd.append('%s: %s' % (f.relative_to(app), info['status']))
    for f in todo:
        sign(cfg, f, verify=False)
    check(cfg, todo)
    return todo, odd


def inno_tool(settings):
    """Программа подписи для ISCC (/S<имя>=<команда>): Inno Setup зовёт этот файл с настройкой и подписываемым файлом
    ($f — путь в кавычках). $q — кавычка, $ в путях удваивается: так их читает Inno Setup."""
    def q(p):
        return '$q' + str(p).replace('$', '$$') + '$q'
    return '/S%s=%s -X utf8 %s %s $f' % (TOOL, q(sys.executable), q(Path(__file__).resolve()),
                                          q(Path(settings).resolve()))


def note(file, info, problem):
    """Строка в запись подписанного (RECORD) — если сборка её ведёт."""
    path = os.environ.get(RECORD)
    if not path:
        return
    file = Path(file)
    line = {'file': str(file.resolve()), 'size': file.stat().st_size if file.is_file() else None,
            'name': (info or {}).get('name'), 'problem': problem}
    with open(path, 'a', encoding='utf-8') as out:
        out.write(json.dumps(line, ensure_ascii=False) + '\n')


def record(path):
    """Записи подписанного (note) — список; нет файла — пусто."""
    try:
        text = Path(path).read_text(encoding='utf-8')
    except OSError:
        return []
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def installer(cfg, setup, path):
    """После Inno Setup: установщик подписан и проверен, а деинсталлятор Inno Setup подписал этой же программой
    (Inno зовёт main — записи в path). Ответ — сведения о подписи установщика и записи о деинсталляторе."""
    setup = Path(setup).resolve()
    seen = record(path)
    bad = sorted({r['problem'] for r in seen if r.get('problem')})
    if bad:
        raise SignError('; '.join(bad))
    others = [r for r in seen if Path(r['file']) != setup]
    if not others:
        raise SignError('Inno Setup signed no uninstaller (SignedUninstaller in PoE2Runbook.iss?)')
    return check(cfg, [setup])[0], others


def main(argv=None):
    """Так подпись зовёт Inno Setup: подписать файл по настройке, проверить, записать (RECORD). Код 1 — не вышло:
    Inno Setup повторит, потом остановит сборку."""
    ap = argparse.ArgumentParser(description='Подписать файл по настройке и проверить подпись (так зовёт Inno Setup).')
    ap.add_argument('settings')
    ap.add_argument('file')
    args = ap.parse_args(argv)
    info, problem = None, None
    try:
        info = sign(load(args.settings), args.file)
    except SignError as e:
        problem = str(e)
    note(args.file, info, problem)
    if problem:
        print('signing failed: %s' % problem, file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
