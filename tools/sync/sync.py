#!/usr/bin/env python3
"""Report skill deployment drift; optionally link local canonical skills."""
import argparse
import base64
from collections import Counter
from datetime import datetime
import hashlib
import os
from pathlib import Path
import shlex
import subprocess
import sys

import yaml

STATES = ('MISSING', 'LINK-OK', 'LINK-OTHER', 'BROKEN-LINK', 'IN-SYNC', 'DRIFT',
          'SCOPE-MISMATCH', 'NO-METADATA', 'EXTRA', 'ERROR')


def metadata(path):
    lines = path.read_text(encoding='utf-8').splitlines()
    if not lines or lines[0].strip() != '---':
        return None
    result = {}
    for line in lines[1:]:
        if line.strip() == '---':
            return result
        if line and not line[0].isspace() and ':' in line:
            key, value = line.split(':', 1)
            if key in ('scope', 'targets', 'machines', 'version'):
                result[key] = yaml.safe_load(value.strip())
    return None


def values(value):
    return value if isinstance(value, list) else [value]


def hashes(directory):
    result = {}
    for root, dirs, files in os.walk(str(directory)):
        dirs[:] = sorted(d for d in dirs if d != '__pycache__')
        for name in sorted(files):
            if name == '.DS_Store':
                continue
            path = Path(root) / name
            digest = hashlib.sha256()
            with path.open('rb') as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(chunk)
            result[path.relative_to(directory).as_posix()] = digest.hexdigest()
    return result


def readable_skill(path):
    if not path.is_dir():
        return False
    try:
        with (path / 'SKILL.md').open('rb') as stream:
            stream.read(1)
    except OSError:
        return False
    return True


def linked_directory(path):
    # Windows junctions are reparse points, but not symbolic links in pathlib.
    return path.is_symlink() or getattr(path, 'is_junction', lambda: False)()


def local_entries(directory):
    entries = {}
    if not directory.exists():
        return entries
    for path in sorted(directory.iterdir()):
        if linked_directory(path):
            kind = 'L' if readable_skill(path) else 'B'
            entries[path.name] = (kind, str(path.resolve()), os.readlink(str(path)))
        elif path.is_dir():
            entries[path.name] = ('D', hashes(path), '')
        else:
            entries[path.name] = ('O', None, '実ディレクトリではありません')
    return entries


def shell_path(path):
    # Expand only a leading ~/ on the destination host; quote everything else.
    if path == '~':
        return '"$HOME"'
    if path.startswith('~/'):
        return '"$HOME"/' + shlex.quote(path[2:])
    return shlex.quote(path)


def remote_entries(host, directory, canonical):
    script = '''set -eu
base=BASE
canonical=CANONICAL
printf 'C\\t%s\\n' "$canonical"
if [ -d "$base" ]; then
 cd "$base"
 for entry in ./* ./.[!.]* ./..?*; do
  [ -e "$entry" ] || [ -L "$entry" ] || continue
  name=${entry#./}
  if [ -L "$entry" ]; then
   target=$(readlink "$entry")
   case "$target" in /*) ;; *) target="$base/$target" ;; esac
   parent=${target%/*}
   leaf=${target##*/}
   if resolved=$(cd "$parent" 2>/dev/null && pwd -P); then target="$resolved/$leaf"; fi
   kind=B
   if [ -d "$entry" ] && [ -f "$entry/SKILL.md" ] && [ -r "$entry/SKILL.md" ]; then kind=L; fi
   printf "$kind\\t%s\\t%s\\n" "$name" "$target"
  elif [ -d "$entry" ]; then
   printf 'D\\t%s\\n' "$name"
   (cd "$entry"
    find . -type d -name __pycache__ -prune -o \
      -type f ! -name .DS_Store -exec sh -c '
       for file do
        digest=$(shasum -a 256 "$file") || exit
        digest=${digest%% *}
        printf "F\\t%s\\t%s\\t%s\\n" "$1" "${file#./}" "$digest"
       done
      ' sh "$name" {} \\;)
  else
   printf 'O\\t%s\\n' "$name"
  fi
 done
fi
'''.replace('BASE', shell_path(directory)).replace('CANONICAL', shell_path(canonical))
    # The inner shell's first positional argument is the skill name.
    script = script.replace('for file do', 'name=$1; shift\n       for file do').replace('"$1" "${file#./}"', '"$name" "${file#./}"')
    proc = subprocess.run(['ssh', '-F', os.path.expanduser('~/.ssh/config'),
                           '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=30',
                           host, 'sh -s'], input=script, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300)
    if proc.returncode:
        raise RuntimeError('SSH: ' + (proc.stderr.strip() or '接続・収集に失敗しました'))
    entries = {}
    root = None
    for line in proc.stdout.splitlines():
        parts = line.split('\t')
        kind = parts[0]
        if kind == 'C' and len(parts) == 2:
            root = parts[1]
        elif kind in ('L', 'B') and len(parts) == 3:
            entries[parts[1]] = (kind, parts[2], parts[2])
        elif kind in ('D', 'O') and len(parts) == 2:
            entries[parts[1]] = (kind, {} if kind == 'D' else None, '')
        elif kind == 'F' and len(parts) == 4:
            entries[parts[1]][1][parts[2]] = parts[3]
        else:
            raise RuntimeError('SSH: 不正な収集結果')
    if root is None:
        raise RuntimeError('SSH: 収集結果がありません')
    return entries, root


def state(entry, source, expected, local=False):
    if entry is None:
        return 'MISSING', ''
    kind, data, detail = entry
    if kind == 'B':
        return 'BROKEN-LINK', detail + '; リンク先ディレクトリまたは SKILL.md が存在しないか読めません'
    if kind == 'L':
        if local:
            data = os.path.normcase(os.path.normpath(data))
            expected = os.path.normcase(os.path.normpath(expected))
        return ('LINK-OK' if data == expected else 'LINK-OTHER'), detail
    if kind != 'D':
        return 'DRIFT', detail or '実ディレクトリではありません'
    changed = sorted(k for k in source.keys() & data.keys() if source[k] != data[k])
    missing = sorted(source.keys() - data.keys())
    extra = sorted(data.keys() - source.keys())
    detail = '; '.join(label + ': ' + ', '.join(names) for label, names in
                       (('異なる', changed), ('不足', missing), ('余分', extra)) if names)
    return ('DRIFT' if detail else 'IN-SYNC'), detail


def create_link(destination, source, mode):
    if mode == 'symlink':
        destination.symlink_to(source, target_is_directory=True)
        return
    # Literal PowerShell strings preserve spaces, quotes and shell metacharacters.
    quote = lambda value: "'" + str(value).replace("'", "''") + "'"
    command = "$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path " + quote(destination) + ' -Target ' + quote(source) + ' | Out-Null'
    encoded = base64.b64encode(command.encode('utf-16-le')).decode('ascii')
    subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive',
                    '-EncodedCommand', encoded], check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)


def apply_link(destination, source, mode='symlink'):
    if mode not in ('symlink', 'junction'):
        raise RuntimeError('未対応の配置方式: ' + mode)
    if mode == 'junction' and (os.name != 'nt' or not hasattr(Path, 'is_junction')):
        raise RuntimeError('junction は Windows / Python 3.12 以降で実行してください')
    destination = destination.absolute()
    source = source.resolve(strict=True)
    if not readable_skill(source):
        raise RuntimeError('配布元の SKILL.md が読めません: ' + str(source))
    backup = None
    if os.path.lexists(str(destination)):
        if linked_directory(destination) or not destination.is_dir():
            raise RuntimeError('安全に退避できない配置先: ' + str(destination))
        if destination.resolve().parent != destination.parent.resolve():
            raise RuntimeError('配置先が想定した親ディレクトリ外です: ' + str(destination))
        base = str(destination.parent) + '.bak-' + datetime.now().strftime('%Y%m%d-%H%M%S')
        backup_root = Path(base)
        number = 1
        while os.path.lexists(str(backup_root)):
            backup_root = Path(base + '-' + str(number))
            number += 1
        backup_root.mkdir()
        if backup_root.resolve().parent != destination.parent.parent.resolve():
            raise RuntimeError('退避先が想定した親ディレクトリ外です: ' + str(backup_root))
        backup = backup_root / destination.name
        destination.rename(backup)
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        create_link(destination, source, mode)
    except Exception as error:
        try:
            # A child process can create the link before reporting a failure.
            # Remove only the expected link entry, never its target or another path.
            if linked_directory(destination) and destination.resolve() == source:
                if destination.is_symlink():
                    destination.unlink()
                else:
                    destination.rmdir()
            elif os.path.lexists(str(destination)):
                raise RuntimeError('配置先に想定外の実体があり、自動削除しません')
            if backup is not None:
                backup.rename(destination)
        except Exception as recovery_error:
            raise RuntimeError('リンク作成に失敗し復元が未完了です。配置先: {}; 元データ: {}; 復元エラー: {}'.format(
                destination, backup if backup is not None else source, recovery_error)) from error
        raise
    return 'リンク作成' + ('; 退避: ' + str(backup) if backup else '')


def cell(value):
    return str(value).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('|', '&#124;').replace('\r', '').replace('\n', '<br>')


def report(machine, apply, rows, extras, errors):
    lines = ['# sync レポート：{}（{}）'.format(cell(machine), 'apply' if apply else 'dry-run'),
             '', '日時: ' + datetime.now().astimezone().isoformat(timespec='seconds'), '',
             '| skill | agent | state | detail |', '| --- | --- | --- | --- |']
    for row in rows:
        lines.append('| ' + ' | '.join(map(cell, row)) + ' |')
    lines += ['', '## EXTRA', '', '| skill | agent | state | detail |', '| --- | --- | --- | --- |']
    for row in extras:
        lines.append('| ' + ' | '.join(map(cell, row)) + ' |')
    if errors:
        lines += ['', '## エラー', ''] + ['- ' + cell(e) for e in errors]
    counts = Counter(row[2] for row in rows + extras)
    counts['ERROR'] += len(errors)
    lines += ['', '## 状態ごとの件数', '', '| state | count |', '| --- | --- |']
    lines += ['| {} | {} |'.format(s, counts[s]) for s in STATES]
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--machine', required=True)
    parser.add_argument('--home', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--out', type=Path)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--force-drift', action='store_true')
    parser.add_argument('--expected-scope', default='personal')
    args = parser.parse_args()
    if args.force_drift and not args.apply:
        parser.error('--force-drift は --apply と併用してください')
    if not args.expected_scope.strip():
        parser.error('--expected-scope は空にできません')
    rows, extras, errors = [], [], []
    code = 0
    try:
        home = args.home.expanduser().resolve()
        try:
            config = yaml.safe_load((home / 'catalog/machines.yaml').read_text(encoding='utf-8'))
            if not isinstance(config, dict):
                raise ValueError('設定はマッピングで指定してください')
            machines = config['machines']
            if not isinstance(machines, dict):
                raise ValueError('machines はマッピングで指定してください')
            machine = machines.get(args.machine)
            if machine is not None:
                if not isinstance(machine, dict) or not isinstance(machine.get('agents', {}), dict):
                    raise ValueError('machine/agents はマッピングで指定してください')
                for settings in machine.get('agents', {}).values():
                    if not isinstance(settings, dict) or not isinstance(settings.get('skills_dir'), str):
                        raise ValueError('agents の skills_dir は文字列で指定してください')
                    if settings.get('mode', 'symlink') not in ('symlink', 'junction'):
                        raise ValueError('mode は symlink または junction を指定してください')
                if machine.get('ssh') is not None and not isinstance(machine['ssh'], str):
                    raise ValueError('ssh は文字列または null で指定してください')
                if 'home_clone' in machine and not isinstance(machine['home_clone'], str):
                    raise ValueError('home_clone は文字列で指定してください')
        except (OSError, yaml.YAMLError, KeyError, TypeError, ValueError) as exc:
            parser.error('設定エラー: ' + str(exc))
        if machine is None:
            parser.error('未知のマシン: ' + args.machine)
        if args.apply and machine.get('ssh') is not None:
            parser.error('--apply はローカルマシンのみ対応しています')
        if machine.get('os') == 'windows' and (os.name != 'nt' or not hasattr(Path, 'is_junction')):
            parser.error('Windows の同期・検査は対象Windows上の Python 3.12 以降で実行してください')
        skills = [(p.parent.name, p.parent, metadata(p))
                  for p in sorted((home / 'skills').glob('*/SKILL.md'))]
        for agent, settings in machine.get('agents', {}).items():
            try:
                directory = Path(settings['skills_dir']).expanduser()
                if machine.get('ssh') is None:
                    entries = local_entries(directory)
                    canonical = str(home / 'skills')
                else:
                    entries, canonical = remote_entries(machine['ssh'], settings['skills_dir'],
                                                        machine.get('home_clone', str(home)) + '/skills')
                selected = set()
                for name, source_path, meta in skills:
                    if meta is None:
                        rows.append((name, agent, 'NO-METADATA', 'frontmatter なし（対象外）'))
                        continue
                    if agent not in values(meta.get('targets')) or not (
                            meta.get('machines') == 'all' or args.machine in values(meta.get('machines'))):
                        continue
                    selected.add(name)
                    if meta.get('scope') != args.expected_scope:
                        rows.append((name, agent, 'SCOPE-MISMATCH',
                                     'scope: {}; expected: {}（対象外）'.format(meta.get('scope'), args.expected_scope)))
                        continue
                    current, detail = state(entries.get(name), hashes(source_path), canonical + '/' + name,
                                            local=machine.get('ssh') is None)
                    if args.apply:
                        if current in ('MISSING', 'IN-SYNC') or (current == 'DRIFT' and args.force_drift):
                            detail = '適用前: ' + current + '; ' + apply_link(directory / name, source_path,
                                                                      settings.get('mode', 'symlink'))
                            current = 'LINK-OK'
                        elif current == 'DRIFT':
                            detail = 'apply対象外（DRIFT）' + ('; ' + detail if detail else '')
                        elif current == 'LINK-OTHER':
                            detail = '警告: 別リンクのため変更しません; ' + detail
                    rows.append((name, agent, current, detail))
                for name in sorted(entries.keys() - selected):
                    extras.append((name, agent, 'EXTRA', entries[name][2]))
            except Exception as exc:
                errors.append(agent + ': ' + str(exc))
                code = 1
    except Exception as exc:
        errors.append(str(exc))
        code = 1
    output = report(args.machine, args.apply, rows, extras, errors)
    try:
        if args.out:
            args.out.write_text(output, encoding='utf-8')
        else:
            sys.stdout.write(output)
    except Exception as exc:
        print('レポート出力失敗: ' + str(exc), file=sys.stderr)
        return 1
    if code == 0 and any(row[2] in (
            'DRIFT', 'MISSING', 'LINK-OTHER', 'BROKEN-LINK',
            'SCOPE-MISMATCH', 'NO-METADATA') for row in rows):
        code = 3
    return code


if __name__ == '__main__':
    sys.exit(main())
