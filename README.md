# local-llm-stack

上位層（API境界・推論制御・統合・観測）を下位層（ハードウェア・量子化形式・推論エンジン）から分離した、6層構成のローカルLLM推論基盤プロジェクトです。

> 現在は **M0（要件確定・ADR・検証基準）** の設計フェーズです。未確定の仕様は [GitHub Issues（M0）](https://github.com/xzyozi/local-llm-stack/issues?q=is%3Aopen+is%3Aissue+milestone%3A%22M0%3A+%E8%A6%81%E4%BB%B6%E7%A2%BA%E5%AE%9A%E3%83%BBADR%E3%83%BB%E6%A4%9C%E8%A8%BC%E5%9F%BA%E6%BA%96%22) で議論し、確定後に正本ドキュメントへ反映します。

## 基本思想

- **制約の影響範囲を閉じ込める**: 物理的なハード制約（メモリ容量・構造・帯域・熱・エンジン機能差）は消せませんが、上位層へ漏らさず、下位アダプタと実行環境プロファイルで吸収します。
- **Core と Optional Capability の分離**: 全エンジンで共通化できる最小契約（Core）と、エンジン固有機能（Optional Capability）を明示的に分けます。
- **オフライン完結・ローカル境界**: 推論・検索・保存はローカルで完結させ、APIは `localhost` 限定で公開する方針です。

## フェーズ構成

| マイルストーン | 目的 |
| :------------- | :--- |
| **M0: 要件確定・ADR・検証基準** | ユースケース、ハードウェア Tier、エンジン選定 ADR、メモリ予算式、API契約、受入基準の確定 |
| **M1: Phase 1 MVP** | `localhost` 限定推論サーバー、メモリ上限ガード、KV `Q8_0`＋Prefix Caching、構造化出力、基本メトリクス計測 |
| **M2: Phase 2 拡張** | 動的LoRA切替、Logits介入、投機的デコーディング、Steering、1ビットLLM対応、マルチエージェント連携 |

## ドキュメント構成・正本

- [`PROJECT.md`](PROJECT.md): プロジェクトの現在状態、対象範囲、次のアクション
- [`CONTEXT.md`](CONTEXT.md): プロジェクト共通の用語集
- [`docs/README.md`](docs/README.md): ドキュメントガバナンス・SSOT・Frontmatter規約
- [`docs/adr/README.md`](docs/adr/README.md): ADR記載ガイドライン
- [`docs/features/README.md`](docs/features/README.md): 要求・課題の管理先方針（GitHub Issue 第一選択）
- [`docs/setup/git_flow_and_branch_policy.md`](docs/setup/git_flow_and_branch_policy.md): ブランチ運用規約
- `pyproject.toml`: Pythonプロジェクトと開発ツールの基本設定
- `.github/workflows/`: CIおよびドキュメント・Mermaid検証ワークフロー
- `.github/scripts/`: CIから呼び出す検証スクリプト

## ドキュメント検証

ローカルでは次のコマンドで、`docs/` とルート `README.md` を検証できます。

```sh
python .github/scripts/validate_docs.py docs README.md
```

Mermaid図を検証する場合は、Node.jsが必要です。

```sh
node .github/scripts/validateMermaidMarkdown.mjs --all
```

## CI契約

プロジェクト固有のビルド・テストは、`.github/ci.sh` または `Makefile` の `ci` ターゲットから実行します。ラッパースクリプトは `set -euo pipefail` を使用し、Makefileでは検証コマンドの失敗を無視しません。

契約が存在しない場合の扱いは、`.github/workflows/ci.yml` がソースコードの有無で動的に決めます。

| 状態                                             | 結果                   |
| :----------------------------------------------- | :--------------------- |
| 契約あり                                         | 契約を実行する         |
| 契約なし・ソースコードあり(派生プロジェクト)     | 設定漏れとして失敗する |
| 契約なし・ソースコードなし(実装着手前の状態)     | 警告のみで成功する     |

ソースコードの判定では、`.github/`、`docs/`、`templates/`、`tests/` を除きます。リポジトリ変数 `CI_REQUIRE_CONTRACT` を `true` にすると契約なしを常に失敗にし、`false` にすると常に警告のみにします。

文書検証の対象は `docs/**/*.md` とルート `README.md` です。文書検証のスクリプトまたはワークフローが変更された場合も起動します。Mermaid検証は同じ文書範囲を対象にし、検証スクリプトと関連ワークフローの変更でも起動します。

TypeScriptプロジェクトでは `package.json` と `package-lock.json` を必ずコミットし、CIは `npm ci` だけを使用します。lockfileがない場合はCIを失敗させます。
