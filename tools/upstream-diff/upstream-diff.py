#!/usr/bin/env python3
"""Compare pristine upstream files with their local counterparts (Python 3.9+).

Mappings between upstream snapshots and local skills are read from
``upstream-diff-mappings.json`` at the repository root. Copy
``upstream-diff-mappings.example.json`` (next to this script) to that
location and edit the entries for your own skills.
"""

import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
MAPPINGS_FILE = ROOT / "upstream-diff-mappings.json"


def load_mappings():
    """Return {name: (upstream_path, local_path, single_file)} from JSON.

    Paths in the JSON file are resolved relative to the repository root
    unless they are absolute. ``single`` marks a one-file mapping.
    """
    if not MAPPINGS_FILE.is_file():
        return {}
    data = json.loads(MAPPINGS_FILE.read_text(encoding="utf-8"))
    result = {}
    for name, entry in data.items():
        upstream = Path(entry["upstream"]).expanduser()
        local = Path(entry["local"]).expanduser()
        if not upstream.is_absolute():
            upstream = ROOT / upstream
        if not local.is_absolute():
            local = ROOT / local
        result[name] = (upstream, local, bool(entry.get("single", False)))
    return result


EXCLUDED = {"__pycache__", ".DS_Store"}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(0, "エラー: " + message + "\n")


def files_under(root):
    result = {}

    def walk_error(error):
        raise error

    for directory, dirs, files in os.walk(root, onerror=walk_error):
        dirs[:] = sorted(name for name in dirs if name not in EXCLUDED)
        for name in sorted(files):
            if name not in EXCLUDED:
                path = Path(directory) / name
                result[path.relative_to(root).as_posix()] = path
    return result


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(65536), b""):
            value.update(block)
    return value.digest()


def show_diff(upstream, local, name):
    try:
        before = upstream.read_bytes()
        after = local.read_bytes()
        if b"\x00" in before or b"\x00" in after:
            raise UnicodeError()
        before = before.decode("utf-8")
        after = after.decode("utf-8")
    except UnicodeError:
        print("  バイナリまたはUTF-8以外: " + name)
        return
    print("※ frontmatter のメタデータ追加は想定内")
    lines = difflib.unified_diff(
        before.splitlines(keepends=True), after.splitlines(keepends=True),
        fromfile="上流/" + name, tofile="正本/" + name,
    )
    for index, line in enumerate(lines):
        if index >= 200:
            print("  ... diff は200行まで（残り省略）")
            break
        sys.stdout.write(line)
        if not line.endswith("\n"):
            sys.stdout.write("\n")


def show_group(label, names):
    print("{}: {}件".format(label, len(names)))
    for name in names:
        print("  " + name)


def compare(name, upstream, local, single, stat):
    print("\n=== {} ===".format(name))
    invalid = False
    for label, path in (("上流", upstream), ("正本", local)):
        if not path.exists():
            print("エラー: {}パスがありません: {}".format(label, path))
            invalid = True
        elif not (path.is_file() if single else path.is_dir()):
            print("エラー: {}パスの種類が不正です: {}".format(label, path))
            invalid = True
    if invalid:
        return
    try:
        left = {upstream.name: upstream} if single else files_under(upstream)
        right = {upstream.name: local} if single else files_under(local)
        left_names, right_names = set(left), set(right)
        changed = []
        for filename in sorted(left_names & right_names):
            try:
                if digest(left[filename]) != digest(right[filename]):
                    changed.append(filename)
            except OSError:
                print("エラー: ファイルを比較できません: " + filename)
        show_group("上流のみ", sorted(left_names - right_names))
        show_group("正本のみ", sorted(right_names - left_names))
        show_group("共通だが内容相違", changed)
        if not stat:
            for filename in changed:
                try:
                    show_diff(left[filename], right[filename], filename)
                except OSError:
                    print("エラー: diff を読み取れません: " + filename)
    except OSError:
        print("エラー: 対応のファイル一覧を取得できません")


def main():
    mappings = load_mappings()
    parser = Parser(description=__doc__)
    parser.add_argument("--name", choices=list(mappings))
    parser.add_argument("--stat", action="store_true", help="件数とファイル名のみ表示")
    args = parser.parse_args()
    if not mappings:
        print("対応表がありません: {} を作成してください"
              "（tools/upstream-diff/upstream-diff-mappings.example.json が雛形です）".format(MAPPINGS_FILE))
        return 0
    for name, mapping in mappings.items():
        if args.name is None or args.name == name:
            compare(name, *mapping, stat=args.stat)
    return 0


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt):
        # Do not expose file contents or exception payloads in diagnostics.
        print("エラー: 処理を完了できませんでした", file=sys.stderr)
    sys.exit(0)
