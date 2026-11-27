# Skills

このディレクトリがスキルの**正本**です。ここだけを編集し、各マシン・各エージェントの配置先へは `tools/sync` がリンク（シンボリックリンク／Windows ではジャンクション）で配布します。

この公開版には実スキルは含まれていません。`_template/` をコピーして、自分のスキルを積んでいくための土台です。

## ディレクトリ規約

```
skills/
  <skill-name>/
    SKILL.md        # 必須。本文＋配布メタデータ（frontmatter）
    skill.yaml      # 推奨。カタログ・検索用のメタデータ
    references/     # 任意。同梱資料
    scripts/        # 任意。同梱スクリプト
    ...             # その他、スキルが必要とするファイル一式
```

- ディレクトリ名がそのままスキル名になります。
- 配置先で直接編集しないでください。編集は必ず正本側で行い、sync で再配布します（配置先の実体編集は sync が `DRIFT` として検知します）。

## SKILL.md の frontmatter 仕様

SKILL.md の先頭に YAML frontmatter を置きます。`sync.py` が読み取るのは `scope` / `targets` / `machines` / `version` の4キーです（`name` / `description` はエージェント側の読み込みに使われます）。

| キー | 必須 | 意味 |
| --- | --- | --- |
| `name` | ○ | スキル名。ディレクトリ名と一致させる |
| `description` | ○ | 1〜3文の説明。「いつ使うか」が分かるように書く |
| `scope` | ○ | 所属スコープ（例：`personal` / `work`）。sync の `--expected-scope` と一致しないスキルは配布対象外になる |
| `targets` | ○ | 配布先エージェント名のリスト。`catalog/machines.yaml` の `agents` のキーと対応 |
| `machines` | ○ | 配布先マシンのリスト、または `all`。マシン名は `catalog/machines.yaml` の `machines` のキーと対応 |
| `version` | ○ | セマンティックバージョン（例：`0.1.0`）。変更のたびに上げる |

例：

```markdown
---
name: my-skill
description: "何をするスキルか、いつ使うかを書く。"
scope: personal
targets: [my-agent]
machines: [my-vm]
version: 0.1.0
---
```

frontmatter が無い SKILL.md は sync の対象外（`NO-METADATA`）として報告されます。

## skill.yaml の書式

カタログ表示や棚卸しのための補助メタデータです。

| キー | 意味 |
| --- | --- |
| `name` | スキル名（SKILL.md と一致） |
| `title` | 表示名 |
| `description` | 説明文 |
| `category` | 分類（自由文字列） |
| `include_in_prompt` | エージェントのプロンプトに常時含めるかどうか |
| `skill_improvement` | 任意。自己改善ループで管理する場合の計測メタデータ（managed / status / evidence_handles / measurement / review_after など）。不要なら省略可 |

雛形は `_template/skill.yaml` を参照してください。
