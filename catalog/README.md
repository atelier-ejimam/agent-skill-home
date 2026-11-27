# Catalog

配布台帳と棚卸し・同期レポートの置き場です。

- `machines.example.yaml` — 台帳の雛形。これを `machines.yaml` にコピーして自分の環境に合わせて編集します。`machines.yaml` 本体（マシン名、SSH別名、配置先パスなどの環境情報）は `.gitignore` 対象で、この repo には含めません。
- `machines.yaml` — 台帳の実体（ローカルのみ）。`tools/sync` が読み取り、スキルの frontmatter と突き合わせて配布状態を判定します。
- `sync-report-<machine>.md` — `tools/sync/sync.py --out` で出力した同期レポートの保存先（ローカルのみ、`.gitignore` 対象）。
- `inventory.md` — `tools/inventory/inventory.py` の出力の保存先として使えます（任意）。
