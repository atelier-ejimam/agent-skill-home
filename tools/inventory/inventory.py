#!/usr/bin/env python3
"""Print a Markdown inventory using only the Python standard library."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys


def argument(value):
    label, sep, path = value.partition('=')
    if not sep or not label or not path:
        raise argparse.ArgumentTypeError('expected LABEL=PATH')
    return label, Path(path).expanduser()


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(65536), b''):
            result.update(block)
    return result.hexdigest()[:16]


def heading(text):
    return next((line[2:].strip() for line in text.splitlines()
                 if line.startswith('# ')), '')


def description(path, skill=False):
    text = path.read_text(encoding='utf-8-sig', errors='replace')
    lines = text.splitlines()
    if not skill or not lines or lines[0].strip() != '---':
        return ' '.join(heading(text).split())[:120]
    end = next((i for i in range(1, len(lines))
                if lines[i].strip() in ('---', '...')), None)
    if end is None:
        return ' '.join(heading(text).split())[:120]
    for i in range(1, end):
        match = re.match(r'^description:\s*(.*)$', lines[i])
        if not match:
            continue
        parts = [match.group(1).strip()]
        for line in lines[i + 1:end]:
            if line and not line[0].isspace():
                break
            parts.append(line.strip())
        if re.fullmatch(r'[>|][+-]?[1-9]?', parts[0]):
            parts.pop(0)
        value = ' '.join(parts).strip()
        if value.startswith('"') and value.endswith('"'):
            try:
                value = json.loads(value)
            except ValueError:
                value = value[1:-1]
        return ' '.join(value.split())[:120]
    return ''


def inventory(path):
    if path.is_symlink():
        return (path.name, 'リンク', 0, 0, '', '')
    skill = path / 'SKILL.md'
    connector = path / 'CONNECTOR.md'
    yaml = path / 'connector.yaml'
    kind = ('skill' if skill.is_file() else
            'connector' if connector.is_file() or yaml.is_file() else 'other')
    files = size = 0
    for directory, dirs, names in os.walk(str(path), followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in ('.git', '__pycache__')
                         and not Path(directory, d).is_symlink())
        for name in names:
            child = Path(directory, name)
            if child.is_file():
                files += 1
                size += child.stat().st_size
    source = next((p for p in (skill, connector, yaml) if p.is_file()), None)
    desc = (description(skill, True) if skill.is_file() else
            description(connector) if kind == 'connector' and connector.is_file()
            else '')
    return (path.name, kind, files, size, digest(source) if source else '', desc)


def cell(value):
    return str(value).replace('\r', ' ').replace('\n', ' ').replace('|', r'\|')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', action='append', type=argument, default=[])
    parser.add_argument('--file', action='append', type=argument, default=[])
    parser.add_argument('--title')
    args = parser.parse_args()
    print('# 棚卸し' + ('：' + cell(args.title) if args.title is not None else ''))
    occurrences = {}
    for is_root, entries in ((True, args.root), (False, args.file)):
        for label, path in entries:
            print('\n## ' + cell(label))
            print('\nパス：' + cell(path))
            if not path.exists():
                print('\n（パスが存在しない）')
                continue
            print('\n| name | kind | files | bytes | hash | description |')
            print('| --- | --- | ---: | ---: | --- | --- |')
            if is_root:
                rows = []
                for child in sorted(path.iterdir(), key=lambda p: p.name):
                    if (not child.name.startswith('.') and child.name != '__pycache__'
                            and child.is_dir()):
                        rows.append(inventory(child))
                        labels = occurrences.setdefault(child.name, [])
                        if label not in labels:
                            labels.append(label)
            else:
                rows = [(path.name, 'file', 1, path.stat().st_size, digest(path), '')]
            for row in rows:
                print('| ' + ' | '.join(cell(value) for value in row) + ' |')
    print('\n## 重複関係\n')
    duplicates = [(name, labels) for name, labels in sorted(occurrences.items())
                  if len(labels) > 1]
    for name, labels in duplicates:
        print('- ' + cell(name) + '：' + '、'.join(cell(label) for label in labels))
    if not duplicates:
        print('重複なし')


if __name__ == '__main__':
    try:
        main()
    except BrokenPipeError:
        # A consumer such as head may finish before the inventory does.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
