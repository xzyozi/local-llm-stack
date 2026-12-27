---
title: "基本設計書"
document_type: "basic_design"
document_number: "LLS-BD-001"
document_role: "normative"
ssot_scope: "system_architecture"
status: "draft"
version: "1.0"
created_at: "2026-12-27"
updated_at: "2026-12-27"
author: "local-llm-stack maintainer"
owner: "local-llm-stack maintainer"
purpose: "local-llm-stack全体の目的・6層アーキテクチャ・責務境界・ハードウェアTier・横断的な非機能方針を定義するため"
related_documents:
  - "ドキュメントガバナンス（相対パス: ../README.md）"
  - "用語集（相対パス: ../../CONTEXT.md）"
  - "ADR-007 Layer 2優先エンジン選定とCapability Matrix方針（相対パス: ../adr/ADR-007_layer2-engine-and-capability-matrix.md）"
  - "PROJECT.md（相対パス: ../../PROJECT.md）"
---

# 基本設計書（システム全体アーキテクチャ定義）

**6層構成・ハードウェア制約分離型ローカルLLM推論ゲートウェイ**

---

## 1. 概要と基本方針

### 1.1 システム目的と対象範囲

本システムは、複数のローカルツール（エディタ拡張、CLI、将来のMCPクライアント等）から共通利用できる、`localhost` 限定のローカルLLM推論ゲートウェイ基盤である。上位層を下位エンジン・ハードウェア固有仕様から分離し、物理的な制約の影響範囲を下位アダプタと実行環境プロファイルへ閉じ込める。

- **対象範囲**:
  - OpenAI互換API（`/v1/chat/completions`, `/v1/embeddings`, `/v1/models`）および管理・計測用REST（`/health`, `/metrics`, `/capabilities`）の境界設計
  - メモリ予算ガード、並列直列化キュー、KVキャッシュ量子化・Prefix Caching 制御、JSON Schema 構造化出力、JSONL観測ログ
  - 設計書、実機ベンチマーク基盤、薄いラッパーとしての最小ゲートウェイ実装
  - Phase 1 では `/v1/embeddings` はAPI境界・スタブ定義に留め、Embedding 実行および Hybrid RAG 統合は Phase 2 で扱う
- **対象外範囲（Non-Goals）**:
  - 24時間常駐の高並列バッチ処理
  - クラウド向け大規模分散推論
  - GUIフロントエンド（Web UI / デスクトップアプリ）
  - モデルのファインチューニング・学習基盤
  - RAM 8GB以下の環境
- **利用者・外部システム**: ローカル端末上で動作するエディタ、CLIツール、検証ベンチマークスクリプト
- **前提・制約**: ハードウェア制約は Tier 単位で管理する（下表）。

| Tier | 想定ハード例 | 役割・上限目安 | 保証範囲 |
| :--- | :----------- | :------------- | :------- |
| Tier 1（主対象） | Apple Silicon ノートPC（ユニファイドメモリ 16GB級） | 7B〜9B Q4／短〜中コンテキスト（推論ほぼ専用基準で重み最大9〜10GB許容） | Phase 1 全要件（KV `Q8_0`・Prefix Cache・二段階SLO目安） |
| Tier 2（互換対象） | Windows / Linux + NVIDIA GPU（VRAM 12GB / RAM 32GB級） | VRAM内モデル〜ハイブリッドオフロード | 同一API・同一Schema・同一テスト通過 |
| Tier 3（最小動作） | CPUのみ（十分なRAMあり） | 0.5B〜1.5B級（定型・分類中心） | API互換のみ（速度SLOは対象外） |
| 対象外 | RAM 8GB以下・24h高並列本番運用 | 対象外 | サポート外 |

- **主要な非機能要件**:

| ID | 区分 | 要件 | 目標値・基準 | 測定方法・確認先 | 正本 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| NFR-001 | 性能 | Decode速度（Tier 1） | 通常時とサーマルスロットリング時の二段階で定義（具体値は実機ベンチで校正） | ベンチマークスイート・JSONLログ | 本書（校正値は今後のTEST文書） |
| NFR-002 | 信頼性 | メモリ予算とスワップ回避 | `利用可能予算 = 総メモリ - OS・常用アプリ予約分 - 安全マージン` を超過させず、10分連続負荷でOOM 0・swap増0 | 連続負荷ベンチマーク | 本書（検証手順は今後のTEST文書） |
| NFR-003 | 品質 | 構造化出力適合性 | JSON Schema 適合率 100% | 標準ベンチマークスイート | 本書（検証手順は今後のTEST文書） |
| NFR-004 | 移植性 | 下位エンジン差替 | 上位コード無変更・設定切替のみで2種類以上のエンジン／環境で同一テスト完走 | 契約テスト・クロス環境検証 | ADR-007 / 本書 |
| NFR-005 | セキュリティ | ローカル境界防御 | `127.0.0.1` / `::1` 限定、`Host` / `Origin` 検証、CORS既定閉鎖、任意Bearerトークン対応 | IF/API仕様・単体テスト | 本書（詳細は今後のIF仕様書） |
| NFR-006 | プライバシー | ログ非保存既定 | JSONLログにプロンプト本文・応答本文をデフォルト非保存（opt-in） | ログ検査テスト | 本書 |
| NFR-007 | 観測性 | 基本メトリクス計測 | TTFT、Decode速度、キュー待ち、ピークRSS、swap差分、Prefix Cacheヒット有無、Schema適合可否、エラーコードをJSONL記録 | JSONL出力確認 | 本書 |

品質ゲートの実行条件・合格基準は今後の環境・開発基盤仕様書（ENV）および `.github/ci.sh` を正本とし、本書には再掲しない。

### 1.2 アーキテクチャ基本原則と課題解決

| # | 課題・ボトルネック | 優先度 | 解決方針・選定技術 | 選定理由・トレードオフ | 担当コンポーネント | 関連文書 |
| :--- | :----------------- | :----: | :----------------- | :--------------------- | :----------------- | :------- |
| 1 | エンジンごとの形式・機能差が上位層へ漏れる | 高 | `llama.cpp` / GGUF を第一正本にし、Capability Matrix と Fail-Fast 拒否を導入 | 複数Tier統一を優先。Apple Silicon 単体ピーク速度は Option の MLX で補完 | C-004, C-005 | [ADR-007](../adr/ADR-007_layer2-engine-and-capability-matrix.md) |
| 2 | 特定エンジンの文法形式（GBNF）にロックインされる | 高 | Layer 4 正本を JSON Schema とし、GBNF変換をアダプタへ閉じる | 移植性を確保できる反面、アダプタ側に変換・検証責務が増える | C-003, C-005 | [ADR-007](../adr/ADR-007_layer2-engine-and-capability-matrix.md) |
| 3 | 16GB環境でのOOM・スワップ・熱ダレによる性能崩壊 | 高 | 予算式に基づく事前ガード、並列=1直列化、段階的降格（①コンテキスト縮小→②直列化→③HTTP 503/429） | 過負荷時は拒否側に倒し、OS不安定化を防ぐ（KV `Q4_0` 降格は明示許可時のみ） | C-002, C-003 | 本書 |
| 4 | 実機GPUやモデルなしのCI環境で回帰テストできない | 中 | モックアダプタを定義し、契約テストとAPI境界検証を分離 | 実機性能は別ベンチで担保する前提でCI再現性を確保 | C-004, C-005 | 本書 |
| 5 | 生成モデルとEmbedding同居による16GB競合 | 中 | Phase 1 は `/v1/embeddings` の境界・スタブに留め、RAG統合を Phase 2 へ分離 | MVPの複雑さとメモリ衝突を回避 | C-001 | 本書 |

### 1.3 本書のSSOT範囲と文書境界

- **本書の正本範囲**: `system_architecture`。システム全体の目的、6層アーキテクチャ、責務、境界、横断的な方針を定義する。
- **詳細設計との境界**: 関数契約、DTO、具体的な制御フロー、状態遷移条件は今後の詳細設計書（DD）を正本とする。
- **データ構造仕様との境界**: 設定スキーマ・観測ログの物理保存形式やローテーション詳細は今後のデータ構造仕様書（DS）を正本とする。
- **IF/API仕様との境界**: エンドポイント詳細、エラーJSONスキーマ、認証ヘッダ契約は今後のIF/API仕様書（IF）を正本とする。
- **ADRとの境界**: エンジン選定とCapability Matrixの判断理由は [ADR-007](../adr/ADR-007_layer2-engine-and-capability-matrix.md) を正本とする。
- **全体ルール**: 文書分類、Frontmatter、ライフサイクル、矛盾時の解決は [`docs/README.md`](../README.md) を正本とする。

---

## 2. システム全体アーキテクチャとコンポーネント分離

### 2.1 全体構造とデータフロー

```mermaid
flowchart TD
    Client["ローカルクライアント (エディタ / CLI / ベンチ)"]
    subgraph L5 ["Layer 5: API・統合ゲートウェイ"]
        Gateway["C-001: HTTP API Gateway / 境界防御"]
        Guard["C-002: メモリ予算ガード / ライフサイクル・キュー制御"]
        Observer["C-006: 観測ロガー (JSONL / 本文非保存既定)"]
    end
    subgraph L4 ["Layer 4: 推論制御"]
        Controller["C-003: 推論コントローラ (JSON Schema / Prefix Cache / KV制御)"]
    end
    subgraph L3 ["Layer 3: アダプタ抽象境界"]
        Registry["C-004: Engine Adapter Interface / Capability Matrix"]
    end
    subgraph L2 ["Layer 2: 推論エンジン (差替可能)"]
        Llama["C-005: llama.cpp / GGUF アダプタ (第一正本)"]
        Mlx["C-005: MLX アダプタ (Tier 1 Option)"]
        Mock["C-005: Mock アダプタ (CI / 契約テスト用)"]
    end
    subgraph L0 ["Layer 0-1: HW / OS / 量子化重み"]
        HW["ローカルHWプロファイル (Tier 1 / 2 / 3) + モデル格納領域"]
    end

    Client -->|"localhost HTTP"| Gateway
    Gateway --> Guard
    Guard --> Controller
    Controller --> Registry
    Registry --> Llama
    Registry --> Mlx
    Registry --> Mock
    Llama --> HW
    Mlx --> HW
    Gateway --> Observer
    Guard --> Observer
    Controller --> Observer
```

### 2.2 コンポーネント責務マッピング

| コンポーネントID | コンポーネント名 | 担当領域・主要責務 | 依存先・依存方向 / 公開I/F | 関連詳細設計書 |
| :--- | :--- | :--- | :--- | :--- |
| C-001 | HTTP API Gateway / 境界防御 | OpenAI互換APIと管理RESTの受付、`Host`/`Origin`検証、CORS閉鎖、任意Bearerトークン検証 | 依存先: C-002, C-006 / 公開I/F: `localhost` HTTP API | 今後の IF / DD |
| C-002 | メモリ予算ガード / ライフサイクル・キュー制御 | 予算式判定、降格順適用、並列度=1直列化キュー、オンデマンド起動・TTLアンロード、切断キャンセル伝播 | 依存先: C-003, C-006 | 今後の DD |
| C-003 | 推論コントローラ | JSON Schema検証、Prefix Caching制御、KV量子化ポリシー（`Q8_0`基準）の適用 | 依存先: C-004, C-006 | 今後の DD |
| C-004 | Engine Adapter Interface / Capability Matrix | Core必須契約とOptional Capability宣言の管理、非対応要求のFail-Fast拒否 | 依存先: C-005 | 今後の DD / [ADR-007](../adr/ADR-007_layer2-engine-and-capability-matrix.md) |
| C-005 | 推論エンジンアダプタ群 | `llama.cpp`（第一正本）、MLX（Tier 1 Option）、Mock（CI用）の実装、JSON Schema→固有制約変換 | 依存先: Layer 0-1（Mockは依存なし） | 今後の DD |
| C-006 | 観測ロガー | TTFT、Decode速度、メモリ・swap差分、Cacheヒット、Schema適合可否等のJSONL出力（本文非保存既定） | 依存先: ローカルログ領域 | 今後の DS / DD |

---

## 3. 動作前提およびシステム境界

### 3.1 実行前提環境

- **対応OS**: macOS（Apple Silicon）、Windows、Linux（Tier 定義に準拠）
- **ランタイム要件**: Python `>=3.10`（既存 `pyproject.toml` に準拠）
- **依存管理の正本**: `pyproject.toml` および `uv.lock`
- **外部依存ツール**: `llama.cpp`（第一正本）、必要に応じて MLX（Tier 1 Option）
- **モデル調達・配置方針**: 配布元（Hugging Face 等）とリビジョン／SHA256 チェックサムを固定し、ローカル専用ディレクトリ（`.gitignore` 対象）に配置する。再配布可否・商用利用可否などのライセンス確認を必須とする。
- **品質目標・品質ゲート**: 今後の環境・開発基盤仕様書および `.github/ci.sh` を正本とする。

### 3.2 安全回路・システム境界方針

- **外部アクター・外部システム**: ローカルクライアントのみを対象とし、外部インターネットへの推論データ送信を行わない（オフライン完結）。
- **入出力と信頼境界**: HTTPリクエスト入力・設定ファイル・モデルファイル・外部出力を境界ごとに検証する。設定値と秘密情報（任意Bearerトークン等）は型付き設定として分離する。
- **認証・認可境界**: `127.0.0.1` / `::1` バインドに加え、`Host`/`Origin`検証、CORS既定閉鎖、任意Bearerトークン認証に対応する。
- **タイムアウトと再試行制御**: 推論要求にはタイムアウトを設定し、クライアント切断時は下位推論へキャンセルを伝播する。
- **排他制御・競合防止**: ファンレス筐体の熱ダレとメモリ超過を防ぐため、同時推論は直列化キューで制御する。
- **失敗時保全契約**: メモリ上限超過や非対応Capability要求時は、暗黙の劣化やクラッシュを許さず、段階的降格またはFail-Fastエラー応答で安全に拒否する。
- **機密情報・監査ログ方針**: 認証情報・秘密鍵をリポジトリやログへ保存しない。JSONL観測ログはプロンプト本文・応答本文をデフォルト非保存（opt-in）とする。

---

## 4. 基本設計における変更管理方針

- 下位文書（IF / DD / DS）は本書を具体化できるが、矛盾してはならない。
- Tier 定義、API境界、非目的、降格方針を変更する場合は、先に本書を更新し、理由を ADR または改訂履歴に記録する。
- エンジン選定や Capability Matrix の判断変更は、[ADR-007](../adr/ADR-007_layer2-engine-and-capability-matrix.md) を削除せず後継 ADR で置き換える。

---

## 5. 改訂履歴 (Change Log)

| 版数 | 改訂日 | 変更者 | 変更内容・変更理由 (Why) |
| :--- | :----- | :----- | :----------------------- |
| Rev.1.0 | 2026-12-27 | local-llm-stack maintainer | 新規作成（M0 Issue #1〜#9 の決定事項を反映） |
