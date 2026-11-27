# agent-skill-home

AIエージェント用の「スキル」（手順書パッケージ）を、**1か所の正本リポジトリで管理し、複数のマシン・複数のエージェントへリンクで配布する**ための土台テンプレートです。

スキル本体はあえて含めていません。ディレクトリ構造・配布メタデータの仕様・同期／棚卸しツールだけを公開しているので、`skills/_template/` をコピーして自分のスキルを好きに積んでいけます。

## 設計の考え方

- **正本は1か所だけ。** スキルの編集はこの repo に対してだけ行う。配置先で直接編集すると、sync が乖離（`DRIFT`）として検知する。
- **配置先はコピーではなくリンク。** 各マシンのエージェントのスキル置き場には、シンボリックリンク（Windows では管理者権限不要のジャンクション）を張る。正本を更新すれば全配置先に即座に反映される。
- **配布先はスキル自身が宣言する。** SKILL.md の frontmatter に `scope` / `targets`（配布先エージェント）/ `machines`（配布先マシン）/ `version` を持たせ、sync が台帳と突き合わせて配布・検査する。「どこにも配られないスキル」を作らない。
- **台帳で全体を把握する。** `catalog/machines.yaml` に「マシン × エージェント × 配置先パス」を記録し、sync レポートと inventory（棚卸し）で状態を可視化する。台帳の実体は環境情報を含むので git 管理外（雛形だけを同梱）。
- **上流の取り込みを追えるようにする。** 外部から取り込んだスキルは、改変前のスナップショットを `upstream/` に保持し、`tools/upstream-diff` で正本との差分を確認しながら更新を取り込む（`upstream/` 自体は各自の環境で用意する）。

## ディレクトリ構成

```
agent-skill-home/
  skills/                 # スキルの正本
    README.md             # ディレクトリ規約・frontmatter 仕様・skill.yaml 書式
    _template/            # 新規スキル用の雛形（SKILL.md / skill.yaml）
    <your-skill>/         # 自分のスキルはここに積む
  catalog/
    machines.example.yaml # 配布台帳の雛形（コピーして machines.yaml にする）
    README.md
  tools/
    sync/                 # 配布・乖離検知（sync.py / test_sync.py / requirements.txt）
    inventory/            # 棚卸し一覧の生成（inventory.py、標準ライブラリのみ）
    upstream-diff/        # 上流スナップショットと正本の差分確認（upstream-diff.py）
  upstream/               # （任意・各自で作成）取り込み元スキルの改変前スナップショット
  LICENSE
```

## セットアップ

前提：Python 3.12 以降（sync）、Git。

```bash
git clone <this-repo> ~/repos/agent-skill-home
cd ~/repos/agent-skill-home

# 1. 配布台帳を用意する（マシン名・配置先を自分の環境に書き換える）
cp catalog/machines.example.yaml catalog/machines.yaml
$EDITOR catalog/machines.yaml

# 2. sync の依存を入れる（PyYAML のみ）
python3 -m venv .venv
.venv/bin/pip install -r tools/sync/requirements.txt

# 3. 自分のスキルを作る
cp -r skills/_template skills/my-skill
$EDITOR skills/my-skill/SKILL.md   # frontmatter の name / targets / machines を合わせる
```

## 使い方

### sync（配布・乖離検知）

```bash
# 検査だけ（dry-run）：状態レポートを標準出力へ
.venv/bin/python tools/sync/sync.py --machine my-vm

# レポートをファイルに残す
.venv/bin/python tools/sync/sync.py --machine my-vm --out catalog/sync-report-my-vm.md

# 配布を実行（リンク作成。ローカルマシンのみ）
.venv/bin/python tools/sync/sync.py --machine my-vm --apply
```

状態の意味：`LINK-OK`（正本へのリンク済み）/ `IN-SYNC`（実体だが内容一致）/ `DRIFT`（内容が乖離）/ `MISSING`（未配置）/ `LINK-OTHER`（別のリンク先）/ `BROKEN-LINK` / `SCOPE-MISMATCH` / `NO-METADATA` / `EXTRA`（正本に無い配置）。

通常の `--apply` は、内容が異なる実体ディレクトリや別のリンクを上書きしません。`DRIFT` は先に差分を正本へ還流・整理し、確認済みの実体を置き換える場合だけ `--apply --force-drift` を使います（元の実体は `<配置先の親>.bak-日時/` に退避され、リンク作成に失敗した場合は復元されます）。SSH 経由の対象マシンは検査のみで、`--apply` はそのマシン上で実行します。同期は手動実行で、常駐処理や自動更新は登録しません。

テスト：

```bash
.venv/bin/python -m unittest discover -s tools/sync
```

### inventory（棚卸し）

スキルやコネクタの一覧（名前・種別・ファイル数・サイズ・ハッシュ・説明）を Markdown 表で出力します。標準ライブラリのみで動作します。

```bash
python3 tools/inventory/inventory.py \
  --root skills=skills \
  --root deployed=~/.my-agent/skills \
  --title "スキル棚卸し" > catalog/inventory.md
```

同じ名前が複数の場所に現れる場合は「重複関係」として末尾にまとめられます。

### upstream-diff（上流との差分）

外部から取り込んだスキルについて、`upstream/` に置いた改変前スナップショットと正本を見比べます。対応表は JSON で用意します。

```bash
cp tools/upstream-diff/upstream-diff-mappings.example.json upstream-diff-mappings.json
$EDITOR upstream-diff-mappings.json   # 自分のスキルに合わせて書き換える
python3 tools/upstream-diff/upstream-diff.py --stat          # 件数とファイル名のみ
python3 tools/upstream-diff/upstream-diff.py --name my-skill # 差分を表示
```

## 運用ルール

1. スキル・ルールの変更はこの repo に対してだけ行う。配置先で編集してしまったら、内容を正本へ還流させる。
2. 新しいスキルは `scope` と `targets` を決めてから書く。
3. 認証情報・個人の機微情報は絶対に入れない。必要な参照は「保管庫の場所」だけを書く。コミット前に grep で自己点検する。
4. 大きな変更は Git のタグで版を切る。
5. 仕事用など別スコープの環境とは、構造・規約を揃えた別 repo で独立運用し、移行はコピー＋ scope 付け替えで行う（repo を跨いだ日常アクセスはしない）。

## ライセンス

MIT License（[LICENSE](LICENSE) 参照）。
