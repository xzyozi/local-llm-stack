# PROJECT.md

このファイルは `local-llm-stack` の現在状態と参照先の索引を保持します。仕様の詳細は各正本ドキュメント（[`docs/README.md`](docs/README.md)）、議論履歴は GitHub Issues、判断理由は `docs/adr/` で管理し、ここへ二重管理しません。

## 概要

- **プロジェクト名**: `local-llm-stack`
- **状態**: `active`（M0 決定完了・M1: Phase 1 MVP 着手準備）
- **最終確認日**: 2026-12-27
- **リポジトリ**: `xzyozi/local-llm-stack`

## 目的

上位層（API境界・推論制御・外部統合・観測）を下位層（ハードウェア・量子化形式・推論エンジン）から分離した、6層構成のローカルLLM推論ゲートウェイ基盤を設計・検証・実装する。

## 対象範囲（M0確定）

- **最優先用途**: 複数ツール共通の推論ゲートウェイ（`localhost` API基盤）
- **成果物形態**: 設計書＋ベンチマーク基盤＋最小ゲートウェイ（薄いラッパー）
- **対象Tier**: Tier 1（Apple Silicon 16GB級）、Tier 2（Win/Linux NVIDIA VRAM 12GB+RAM 32GB級）、Tier 3（CPUのみ・API互換のみ）
- **非目的（Non-Goals）**: 24時間常駐の高並列バッチ処理、クラウド向け大規模分散推論、GUIフロントエンド、モデルのファインチューニング・学習基盤、RAM 8GB以下の環境

## フェーズ状況

- **`M0: 要件確定・ADR・検証基準`**: **完了**（Issue #1〜#9 全件クローズ、ADR-007 および `LLS-BD-001` 反映済み）
- **`M1: Phase 1 MVP`**: 進行中（Issue #12〜#19、`LLS-IF-001` / `LLS-DS-001` 作成中）
- **`M2: Phase 2 拡張`**: Phase 1 完了後に着手（Embedding / Hybrid RAG 統合、動的LoRA切替、投機的デコーディング等）

## 次のアクション

1. `LLS-IF-001` / `LLS-DS-001` の PR マージ後に Issue #12 をクローズする。
2. Issue #13（`.github/ci.sh`・Pythonパッケージ骨格・Mockアダプタ）から実装へ着手する。

## 正本・規約へのリンク

- プロジェクト概要: [`README.md`](README.md)
- 用語集: [`CONTEXT.md`](CONTEXT.md)
- 基本設計書: [`docs/design/LLS-BD-001_基本設計書.md`](docs/design/LLS-BD-001_基本設計書.md)
- IF/API仕様書: [`docs/design/LLS-IF-001_IF仕様書.md`](docs/design/LLS-IF-001_IF仕様書.md)
- データ構造仕様書: [`docs/design/LLS-DS-001_データ構造仕様書.md`](docs/design/LLS-DS-001_データ構造仕様書.md)
- ADR-007（Layer 2エンジン選定・Capability Matrix）: [`docs/adr/ADR-007_layer2-engine-and-capability-matrix.md`](docs/adr/ADR-007_layer2-engine-and-capability-matrix.md)
- 文書ガバナンス: [`docs/README.md`](docs/README.md)
- ADRガイドライン: [`docs/adr/README.md`](docs/adr/README.md)
- 課題管理方針: [`docs/features/README.md`](docs/features/README.md)
- ブランチ運用規約: [`docs/setup/git_flow_and_branch_policy.md`](docs/setup/git_flow_and_branch_policy.md)
