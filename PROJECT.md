# PROJECT.md

このファイルは `local-llm-stack` の現在状態と参照先の索引を保持します。仕様の詳細は各正本ドキュメント（[`docs/README.md`](docs/README.md)）、議論履歴は GitHub Issues、判断理由は `docs/adr/` で管理し、ここへ二重管理しません。

## 概要

- **プロジェクト名**: `local-llm-stack`
- **状態**: `waiting`（M0: 要件確定・ADR・検証基準の壁打ち中）
- **最終確認日**: 2026-12-27
- **リポジトリ**: `xzyozi/local-llm-stack`

## 目的

上位層（API境界・推論制御・外部統合・観測）を下位層（ハードウェア・量子化形式・推論エンジン）から分離した、6層構成のローカルLLM推論基盤を設計・検証・実装する。

## 対象範囲（現時点の前提・M0で確定）

- **対象**: コンシューマ端末（Apple Silicon ユニファイドメモリ、NVIDIA GPU + ホストRAM、CPUのみ等）でのローカル・オフライン推論基盤
- **想定フェーズ**:
  - `M0`: 要件確定・ADR・検証基準
  - `M1`: Phase 1 MVP（最小要件）
  - `M2`: Phase 2 拡張
- **対象外（暫定）**: 24時間常駐の高並列バッチ処理、大規模クラウド分散推論（詳細は Issue #1・#2 で確定）

## 現在の論点（M0 Issues）

- #1 最優先ユースケース・非目的・成果物形態の確定
- #2 ハードウェア Tier とサポート下限の確定
- #3 ADR: Layer 2 優先エンジン選定と Capability Matrix
- #4 メモリ予算式・降格優先順位・SLO の確定
- #5 Embedding / RAG の Phase 1 スコープと同居戦略
- #6 API契約・エラー規約・localhostセキュリティ要件
- #7 JSONL観測スキーマと MVP受入基準（DoD）・ベンチ手順
- #8 モデル選定・取得・キャッシュ管理方針の確定
- #9 実装言語・モック戦略・CI契約の確定

## 次のアクション

1. Issue #1〜#9 を順に壁打ちし、決定事項を各 Issue に記録する。
2. Layer 2 優先エンジン選定（#3）を `docs/adr/` に正式な ADR として作成する。
3. 確定した要件・設計を `docs/` の正規文書へ反映し、`M1: Phase 1 MVP` の実装 Issue を起票する。

## 正本・規約へのリンク

- プロジェクト概要: [`README.md`](README.md)
- 用語集: [`CONTEXT.md`](CONTEXT.md)
- 文書ガバナンス: [`docs/README.md`](docs/README.md)
- ADRガイドライン: [`docs/adr/README.md`](docs/adr/README.md)
- 課題管理方針: [`docs/features/README.md`](docs/features/README.md)
- ブランチ運用規約: [`docs/setup/git_flow_and_branch_policy.md`](docs/setup/git_flow_and_branch_policy.md)
