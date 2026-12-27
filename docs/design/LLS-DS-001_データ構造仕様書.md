---
title: "データ構造・状態設計書"
document_type: "data_structure_specification"
document_number: "LLS-DS-001"
document_role: "normative"
ssot_scope: "persistent_data"
status: "draft"
version: "1.0"
created_at: "2026-12-27"
updated_at: "2026-12-27"
author: "local-llm-stack maintainer"
owner: "local-llm-stack maintainer"
purpose: "local-llm-stackの型付き設定ファイル、モデルメタデータ、JSONL観測ログの永続化スキーマおよび排他・原子書き込み契約を定義するため"
related_documents:
  - "ドキュメントガバナンス（相対パス: ../README.md）"
  - "用語集（相対パス: ../../CONTEXT.md）"
  - "LLS-BD-001 基本設計書（相対パス: ./LLS-BD-001_基本設計書.md）"
  - "LLS-IF-001 IF/API仕様書（相対パス: ./LLS-IF-001_IF仕様書.md）"
---

# データ構造・状態設計書（スキーマ・永続化・状態定義）

**型付き設定プロファイル・モデルマニフェスト・JSONL観測ログ**

---

## 1. 概要とデータ管理方針

### 1.1 管理対象データの目的

- **管理対象**: 実行環境プロファイル設定、登録モデルメタデータ（重み本体は除く）、リクエスト単位のJSONL観測ログ
- **データ形式・文字コード・改行**: 設定・マニフェストは JSON または TOML（実装時に1形式へ固定、UTF-8、BOMなし、LF）。観測ログは JSONL（1行1JSONオブジェクト、UTF-8、LF）。
- **時刻の基準**: UTC、ISO 8601 形式（ミリ秒精度、末尾 `Z`）。
- **スキーマの正本形式**: 本書のフィールド仕様表（実装時は型付きモデル／JSON Schema で検証）。
- **機密性・個人情報分類**:
  - Bearer トークン等の秘密値は設定ファイルへ平文保存しない（環境変数名または外部秘密ファイル参照のみ保持）。
  - JSONL 観測ログは **プロンプト本文・応答本文をデフォルト非保存** とする（デバッグ時の明示 `opt-in` のみ許可）。

### 1.2 データ境界 (DAO / 永続化ストレージ正本)

- **本書の正本範囲**: `persistent_data`。ファイルシステム上に永続化される設定・モデルマニフェスト・観測ログのスキーマと永続化契約の正本とする。
- **DTOとの使い分け**: メモリ上のモジュール間DTOは今後の詳細設計書（DD）を正本とする。
- **IFとの関係**: HTTPリクエスト／レスポンス形式は [LLS-IF-001](LLS-IF-001_IF仕様書.md) を正本とし、本書は保存後の形式のみを定義する。
- **責務の対象外**: 予算式判定や降格ロジックの制御フローはDD、モデル取得手順は運用手順書（OP）へ委譲する。
- **矛盾時の扱い**: 文書の更新日ではなく、該当する `ssot_scope` の正本を更新し、関連文書を追従させる。

### 1.3 ファイル配置および階層構造

| データ種別 | 相対パス / 命名規則 | 保持内容 | 所有者・アクセス権 | 保持・バックアップ・復旧 |
| :--- | :--- | :--- | :--- | :--- |
| 設定プロファイル | `config/{profile}.toml`（または `.json`） | Tier、エンジン選択、メモリ予算、境界防御設定 | 実行ユーザー（`0600` 推奨） | Git管理は秘密を含まないサンプル（`.example`）のみ |
| モデルマニフェスト | `models/manifest.json` | モデルID、配布元、リビジョン、SHA256、ライセンス情報 | 実行ユーザー（`0644`） | Git管理外（`models/` は `.gitignore` 対象）。再生成可能 |
| モデル重み本体 | `models/{model_id}/{filename}` | GGUF等の量子化重み | 実行ユーザー | Git管理外。配布元から再取得＋SHA256検証 |
| JSONL観測ログ | `logs/metrics-{YYYY-MM-DD}.jsonl` | リクエスト単位の性能・メモリ・エラー指標 | 実行ユーザー（`0600` 推奨） | 日次ローテーション。既定30日保持、超過分は圧縮または削除 |
| 排他ロックファイル | `logs/.metrics.lock` | 複数プロセスからの同時ローテーション防止 | 実行ユーザー（`0600`） | 起動時・異常終了時に stale lock を回収 |

---

## 2. データ構造およびスキーマ定義

### 2.1 エンティティ関係・データモデル構造

```mermaid
erDiagram
    RUNTIME_PROFILE ||--o{ MODEL_ENTRY : references
    RUNTIME_PROFILE ||--o{ METRIC_EVENT : configures
    MODEL_ENTRY ||--o{ METRIC_EVENT : measured_for

    RUNTIME_PROFILE {
        string profile_id PK
        string schema_version
        string tier
        string backend
        string bind_host
        int bind_port
        int total_memory_mb
        int reserved_memory_mb
        int safety_margin_mb
        int max_queue_depth
        int idle_ttl_sec
        int request_timeout_sec
        string kv_cache_quant_default
        bool allow_kv_q4_0
        bool log_content_opt_in
        string auth_token_env
    }
    MODEL_ENTRY {
        string model_id PK
        string backend_format
        string source_url
        string revision
        string sha256
        string license
        string local_path
        int weight_mb
        int max_context_tokens
    }
    METRIC_EVENT {
        string request_id PK
        string timestamp
        string profile_id FK
        string model_id FK
        string backend
        string quant
        int prompt_tokens
        int completion_tokens
        int queue_wait_ms
        int ttft_ms
        float decode_tok_s
        int peak_rss_mb
        int swap_delta_mb
        bool prefix_cache_hit
        bool schema_valid
        string thermal_state
        string status
        string error_code
        string degraded_actions
    }
```

### 2.2 データモデル・フィールド仕様

#### `RUNTIME_PROFILE`（型付き設定）

| フィールド名 | データ型 | 必須性 | NULL可 | デフォルト値 | 許容値・制約条件 | 互換性・移行メモ |
| :--- | :--- | :---: | :---: | :--- | :--- | :--- |
| `profile_id` | 文字列 | 必須 | 不可 | — | 英数字・`-`・`_`（一意） | 識別キー |
| `schema_version` | 文字列 | 必須 | 不可 | `"1.0"` | `MAJOR.MINOR` | 破壊的変更時に MAJOR 増加 |
| `tier` | 文字列 | 必須 | 不可 | `"tier1"` | `"tier1"` / `"tier2"` / `"tier3"` | — |
| `backend` | 文字列 | 必須 | 不可 | `"llama_cpp"` | `"llama_cpp"` / `"mlx"` / `"mock"` | — |
| `bind_host` | 文字列 | 必須 | 不可 | `"127.0.0.1"` | `"127.0.0.1"` / `"::1"` のみ | 非ループバックは起動拒否 |
| `bind_port` | 整数 | 必須 | 不可 | `8080` | `1024`〜`65535` | — |
| `total_memory_mb` | 整数 | 必須 | 不可 | — | `> 8192`（8GB以下は対象外） | 実機検出値との整合検証対象 |
| `reserved_memory_mb` | 整数 | 必須 | 不可 | `4096` | `>= 0` | 推論ほぼ専用基準で調整可 |
| `safety_margin_mb` | 整数 | 必須 | 不可 | `1024` | `>= 512` | — |
| `max_queue_depth` | 整数 | 必須 | 不可 | `8` | `>= 1` | 同時推論は常に1へ直列化 |
| `idle_ttl_sec` | 整数 | 必須 | 不可 | `300` | `0`（無効）または `>= 10` | アイドル時アンロード待機秒 |
| `request_timeout_sec` | 整数 | 必須 | 不可 | `120` | `>= 5` | — |
| `kv_cache_quant_default` | 文字列 | 必須 | 不可 | `"q8_0"` | `"q8_0"` / `"q4_0"` / `"f16"` | 基準上限は `"q8_0"` |
| `allow_kv_q4_0` | 真偽値 | 必須 | 不可 | `false` | `true` / `false` | 明示許可時のみ `q4_0` 降格可 |
| `log_content_opt_in` | 真偽値 | 必須 | 不可 | `false` | `true` / `false` | 既定は必ず `false`（本文非保存） |
| `auth_token_env` | 文字列 | 任意 | 可 | `null` | 環境変数名のみ（平文トークン禁止） | 未設定時はトークン認証無効 |

#### `MODEL_ENTRY`（モデルマニフェスト）

| フィールド名 | データ型 | 必須性 | NULL可 | デフォルト値 | 許容値・制約条件 | 互換性・移行メモ |
| :--- | :--- | :---: | :---: | :--- | :--- | :--- |
| `model_id` | 文字列 | 必須 | 不可 | — | 一意の論理モデルID | API `model` と対応 |
| `backend_format` | 文字列 | 必須 | 不可 | `"gguf"` | `"gguf"` / `"mlx_safetensors"` | — |
| `source_url` | 文字列 | 必須 | 不可 | — | 配布元URL（例: Hugging Face） | 認証トークンを含めない |
| `revision` | 文字列 | 必須 | 不可 | — | タグまたはコミットハッシュ | 再現性のため固定必須 |
| `sha256` | 文字列 | 必須 | 不可 | — | 64桁16進数（小文字） | ロード前検証対象 |
| `license` | 文字列 | 必須 | 不可 | — | SPDX識別子または規約名 | 再配布・商用可否確認用 |
| `local_path` | 文字列 | 必須 | 不可 | — | `models/` 配下の相対パス | `..` を含むパスは拒否 |
| `weight_mb` | 整数 | 必須 | 不可 | — | `> 0` | メモリ予算ガード入力値 |
| `max_context_tokens` | 整数 | 必須 | 不可 | `4096` | `>= 512` | 降格時の上限基準 |

#### `METRIC_EVENT`（JSONL観測ログ 1行あたり）

| フィールド名 | データ型 | 必須性 | NULL可 | デフォルト値 | 許容値・制約条件 | 互換性・移行メモ |
| :--- | :--- | :---: | :---: | :--- | :--- | :--- |
| `request_id` | 文字列 | 必須 | 不可 | — | UUID v4（`X-Request-Id` と一致） | 相関キー |
| `timestamp` | 文字列 | 必須 | 不可 | — | UTC ISO 8601（末尾 `Z`） | — |
| `profile_id` | 文字列 | 必須 | 不可 | — | `RUNTIME_PROFILE.profile_id` | — |
| `model_id` | 文字列 | 必須 | 不可 | — | `MODEL_ENTRY.model_id` または要求値 | — |
| `backend` | 文字列 | 必須 | 不可 | — | `"llama_cpp"` / `"mlx"` / `"mock"` | — |
| `quant` | 文字列 | 任意 | 可 | `null` | 例: `"Q4_K_M"` | — |
| `prompt_tokens` | 整数 | 任意 | 可 | `null` | `>= 0` | エラー早期拒否時は `null` |
| `completion_tokens` | 整数 | 任意 | 可 | `null` | `>= 0` | — |
| `queue_wait_ms` | 整数 | 必須 | 不可 | `0` | `>= 0` | — |
| `ttft_ms` | 整数 | 任意 | 可 | `null` | `>= 0` | 生成未到達時は `null` |
| `decode_tok_s` | 浮動小数 | 任意 | 可 | `null` | `>= 0.0` | 生成0トークン時は `null` |
| `peak_rss_mb` | 整数 | 任意 | 可 | `null` | `>= 0` | 計測可能時のみ |
| `swap_delta_mb` | 整数 | 任意 | 可 | `null` | リクエスト前後差分（負値可） | 計測可能時のみ |
| `prefix_cache_hit` | 真偽値 | 任意 | 可 | `null` | `true` / `false` | 非対応時は `null` |
| `schema_valid` | 真偽値 | 任意 | 可 | `null` | JSON Schema要求時のみ `true` / `false` | 未要求時は `null` |
| `thermal_state` | 文字列 | 任意 | 可 | `null` | OS取得値（例: `"nominal"` / `"fair"` / `"serious"` / `"critical"`） | 取得不可環境は `null` |
| `status` | 文字列 | 必須 | 不可 | — | `"ok"` / `"error"` / `"cancelled"` | — |
| `error_code` | 文字列 | 任意 | 可 | `null` | [LLS-IF-001](LLS-IF-001_IF仕様書.md) §4 のエラーコード | 正常時は `null` |
| `degraded_actions` | 文字列配列 | 必須 | 不可 | `[]` | 例: `["context_shrunk", "serialized"]` | 降格なし時は空配列 |

> プロンプト本文・応答本文フィールドは上記スキーマに含めない。`log_content_opt_in = true` の明示設定時のみ、別ファイルまたは明示的なデバッグ用イベントとして分離する。

---

## 3. 永続化・原子置換契約・排他制御

### 3.1 原子的書き込み契約

設定ファイルおよびモデルマニフェスト（`models/manifest.json`）を更新する際は以下を必須とする。

1. **一時ファイル生成**: 対象と同一ディレクトリに `{filename}.tmp.{pid}` を作成し全量を書き出す。
2. **物理書き込み保証**: `flush()` および `fsync()` を実行する。失敗時は一時ファイルを削除し正本を変更しない。
3. **原子的置換**: `os.replace()` で正本ファイルを置換する。
4. **一時ファイル清掃**: 例外時および起動時に24時間以上前の残存 `.tmp.*` を検出して削除する。
5. **復旧確認**: 起動時に JSON/TOML 構文検証と型付きスキーマ検証を行い、破損時は起動を停止して通知する。

JSONL 観測ログは1行単位の追記（append）とし、改行コード LF で必ずレコードを完結させる。

### 3.2 排他制御仕様 (FileLock)

- **ロック対象ファイル**: `logs/.metrics.lock`（ログ日次ローテーションおよびマニフェスト更新時）
- **ロック識別情報**: PID、取得時刻（UTC ISO 8601）のみ（機密情報を含めない）
- **ロック獲得待ち方針**: タイムアウト付き待機（最大 5 秒）
- **取得失敗時の処理**: マニフェスト更新はエラー終了。ログ追記時は標準エラーへ警告し推論本体は停止させない。
- **stale lock の判定・回収**: 取得から 60 秒超過かつ所有 PID が存在しない場合に回収する。
- **正常終了 / 異常終了時の解放**: `finally` 節で必ずアンロックし、強制終了残骸は次回 stale 判定で回収する。

---

## 4. データライフサイクルと互換性保全

### 4.1 フォーマット移行と互換性ルール

| 移行元バージョン | 移行先バージョン | 実行契機 | 変換内容・保持する旧フィールド | ロールバック可否・方法 | 失敗時の扱い |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `1.0` | `1.x`（後方互換追加） | 読み込み時 | 新規任意項目は既定値で補完、未知キーは無視または警告 | 可（旧版でそのまま読込可） | 起動停止せず警告ログ |
| `1.0` | `2.0`（破壊的変更） | 明示移行コマンド（必要時に設計） | 後続DS改訂で定義 | 旧ファイル退避により復元可 | 正本を保持して中断 |

---

## 5. 作成完了チェック

- [x] `document_role`、`ssot_scope`、`status`、`owner`をFrontmatterへ設定した。
- [x] 管理対象、データ形式、文字コード、時刻基準、スキーマの正本形式を記入した。
- [x] 全エンティティがER図とフィールド仕様の双方に定義され、関係・カーディナリティが一致している。
- [x] 必須性、NULL可否、既定値、列挙値、制約、サイズ/範囲上限を記入した。
- [x] ファイルの相対パス、アクセス権、保持期間、復旧方針を記入した。
- [x] 原子書き込み・FileLock契約を記入した。
- [x] 未置換の `[ ... ]`、サンプル固有名、記入指示ブロックが残っていない。

---

## 6. 改訂履歴 (Change Log)

| 版数 | 改訂日 | 変更者 | 変更内容・変更理由 (Why) |
| :--- | :----- | :----- | :----------------------- |
| Rev.1.0 | 2026-12-27 | local-llm-stack maintainer | 新規作成（M0決定事項・設定・モデルマニフェスト・JSONL観測ログを正本化） |
