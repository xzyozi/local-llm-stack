---
title: "IF/API仕様書"
document_type: "interface_specification"
document_number: "LLS-IF-001"
document_role: "normative"
ssot_scope: "external_interface"
status: "draft"
version: "1.0"
created_at: "2026-12-27"
updated_at: "2026-12-27"
author: "local-llm-stack maintainer"
owner: "local-llm-stack maintainer"
purpose: "local-llm-stackゲートウェイがlocalhost限定で公開するOpenAI互換API・管理REST・エラー契約・境界防御を定義するため"
related_documents:
  - "ドキュメントガバナンス（相対パス: ../README.md）"
  - "用語集（相対パス: ../../CONTEXT.md）"
  - "LLS-BD-001 基本設計書（相対パス: ./LLS-BD-001_基本設計書.md）"
  - "LLS-DS-001 データ構造仕様書（相対パス: ./LLS-DS-001_データ構造仕様書.md）"
  - "ADR-007 Layer 2優先エンジン選定とCapability Matrix方針（相対パス: ../adr/ADR-007_layer2-engine-and-capability-matrix.md）"
---

# IF/API仕様書（外部インターフェース契約）

**localhost 限定 OpenAI互換推論API および 管理・計測用 REST API**

---

## 1. 概要とSSOT境界

### 1.1 対象インターフェースの目的

- **提供者 / 利用者**: `local-llm-stack` ゲートウェイ（提供者） / ローカル端末上のエディタ拡張、CLIツール、検証ベンチマークスクリプト（利用者）
- **連携の目的**: 下位推論エンジン（`llama.cpp` / MLX / Mock）の差異を隠蔽し、単一のローカルHTTP API契約でテキスト生成・構文制約付き出力・観測情報取得を提供する。
- **対象範囲**:
  - OpenAI互換エンドポイント: `POST /v1/chat/completions`, `POST /v1/embeddings`（Phase 1はスタブ）, `GET /v1/models`
  - 管理・計測用最小REST: `GET /health`, `GET /metrics`, `GET /capabilities`
- **対象外**:
  - 外部ネットワーク（LAN / インターネット）への公開
  - GUIフロントエンド専用API
  - Phase 1 での Embedding 実行および Hybrid RAG 検索API（Phase 2 で拡張）

### 1.2 単一責任範囲 (SSOT) と文書境界

- **本書の正本範囲**: `external_interface`。システム境界を越えて受け渡すAPI、エラー応答、認証、互換性の正本とする。
- **DDとの関係**: 内部DTO、キュー制御、アダプタ変換、状態遷移は今後の詳細設計書（DD）を正本とする。
- **DSとの関係**: 設定ファイルおよびJSONL観測ログの物理保存形式は [LLS-DS-001](LLS-DS-001_データ構造仕様書.md) を正本とする。
- **BDとの関係**: 6層境界・ハードウェアTier・全体方針は [LLS-BD-001](LLS-BD-001_基本設計書.md) を正本とする。
- **責務の対象外**: 予算式計算の内部手順やエンジン固有フラグは本書で定義せず、DDおよび各アダプタ設計へ委譲する。
- **矛盾時の扱い**: 文書の更新日ではなく、該当する `ssot_scope` の正本を更新し、関連文書を追従させる。

---

## 2. インターフェース共通仕様

### 2.1 インターフェース一覧

| IF-ID | インターフェース名 | 方向 | 方式 | 相手先 | 対応コンポーネント | 状態 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| IF-001 | チャット生成（`POST /v1/chat/completions`） | 提供 | REST / JSON（SSE任意） | ローカルクライアント | C-001, C-002, C-003 | 計画（Phase 1） |
| IF-002 | モデル一覧（`GET /v1/models`） | 提供 | REST / JSON | ローカルクライアント | C-001, C-004 | 計画（Phase 1） |
| IF-003 | Embedding境界スタブ（`POST /v1/embeddings`） | 提供 | REST / JSON | ローカルクライアント | C-001 | 計画（Phase 1スタブ） |
| IF-004 | ヘルス確認（`GET /health`） | 提供 | REST / JSON | ローカルクライアント / 運用CLI | C-001, C-002 | 計画（Phase 1） |
| IF-005 | メトリクス要約（`GET /metrics`） | 提供 | REST / JSON | ベンチ・監視CLI | C-001, C-006 | 計画（Phase 1） |
| IF-006 | 機能宣言取得（`GET /capabilities`） | 提供 | REST / JSON | ローカルクライアント | C-001, C-004 | 計画（Phase 1） |

### 2.2 共通ルール

- **プロトコル・トランスポート**: HTTP/1.1。バインド先は `127.0.0.1` または `::1` のみに限定する（`0.0.0.0` / `::` は既定で拒否）。
- **データ形式・文字コード**: JSON（UTF-8、BOMなし）。`stream=true` の場合のみ `text/event-stream`（SSE）。
- **時刻・タイムゾーン**: UTC、ISO 8601 形式（例: `2026-12-27T07:45:00.123Z`）。OpenAI互換フィールド `created` は UNIX 秒（整数）。
- **識別子・相関ID**: レスポンスヘッダ `X-Request-Id` を必ず返す。クライアント指定がある場合は形式検証後に採用し、未指定時はゲートウェイが UUID v4 を発番する。
- **タイムアウト・再試行**:
  - 生成系（IF-001）はプロファイル設定のタイムアウト上限を適用する。
  - クライアント切断検知時は下位推論へキャンセルを伝播する。
  - サーバー側での自動再試行は原則行わない（冪等性なし）。
- **利用制限**: 同時推論は直列化キュー（並列度=1）で制御する。キュー上限超過時またはメモリ予算超過時は HTTP `429` / `503` を返す。リクエストボディサイズ上限は型付き設定で制限する。

---

## 3. 認証・認可・ローカル境界防御

| 項目 | 内容 |
| :--- | :--- |
| バインド境界 | `127.0.0.1` / `::1` のみ。非ループバック指定は起動時に拒否する（明示的な無効化設定は非推奨） |
| `Host` / `Origin` 検証 | `Host` は許可リスト（`127.0.0.1`, `localhost`, `[::1]` および設定ポート）と一致必須。`Origin` ヘッダ存在時は明示許可リスト一致のみ通す（DNSリバインディング・CSRF対策） |
| CORS | デフォルト閉鎖（許可オリジン未設定時は `Access-Control-Allow-Origin` を返さない） |
| 認証方式 | 任意の Bearer トークン（`Authorization: Bearer <token>`）。設定でトークンが有効な場合、管理系・推論系とも検証必須（`/health` は最小生存応答のみ許可する構成も選択可） |
| 資格情報の管理 | 環境変数または秘密ファイルで注入する。設定ファイル本体・Git・ログへ平文保存しない（詳細は [LLS-DS-001](LLS-DS-001_データ構造仕様書.md)） |
| 権限不足・検証失敗時の応答 | 認証失敗 `401`（`ERR-AUTH-001`）、`Host`/`Origin` 不正 `403`（`ERR-SEC-001`） |

---

## 4. 共通エラー応答スキーマ

全エンドポイントはエラー時に以下の JSON 構造を返す（OpenAI互換 `error` オブジェクト＋本システム拡張 `code` / `request_id`）。

```json
{
  "error": {
    "message": "Requested capability 'lora_hot_swap' is not supported by active backend 'llama_cpp'.",
    "type": "unsupported_capability",
    "code": "ERR-CAP-001",
    "param": "lora",
    "retryable": false,
    "request_id": "550e8400-e29b-41d4-a716-446655440000"
  }
}
```

### エラーコード一覧

| エラーコード | HTTP | `type` | 発生条件 | 再試行可否 |
| :--- | :---: | :--- | :--- | :---: |
| `ERR-REQ-001` | 400 | `invalid_request_error` | リクエストJSON不正、必須項目欠落、型・範囲違反 | 不可 |
| `ERR-CAP-001` | 400 / 501 | `unsupported_capability` | アクティブエンジンが非対応の Capability を要求（Fail-Fast） | 不可 |
| `ERR-AUTH-001` | 401 | `authentication_error` | Bearer トークン必須設定時に未指定または不一致 | 不可 |
| `ERR-SEC-001` | 403 | `forbidden_origin` | `Host` または `Origin` が許可リスト外 | 不可 |
| `ERR-MOD-001` | 404 | `model_not_found` | 未登録または利用不可のモデル名を指定 | 不可 |
| `ERR-EMB-001` | 501 | `not_implemented` | Phase 1 で `/v1/embeddings` を呼び出し（スタブ境界） | 不可 |
| `ERR-QUE-001` | 429 | `queue_full` | 直列化キューの待機上限を超過 | 可（バックオフ） |
| `ERR-MEM-001` | 503 | `memory_budget_exceeded` | メモリ予算超過（降格手順実施後も収まらない場合） | 条件付き |
| `ERR-SCH-001` | 422 / 500 | `schema_validation_failed` | 構造化出力が要求 JSON Schema に適合しない | 条件付き |
| `ERR-TMO-001` | 504 | `timeout` | 推論またはキュー待機がタイムアウト上限を超過 | 条件付き |
| `ERR-CLI-001` | 499 | `client_disconnected` | 推論途中でクライアントが切断しキャンセル伝播した | — |
| `ERR-INT-001` | 500 | `internal_error` | 予期しない内部障害・下位エンジン異常終了 | 条件付き |

---

## 5. インターフェース別契約

### 5.1 契約（IF-ID: IF-001）`POST /v1/chat/completions`

- **概要**: テキスト生成および JSON Schema 制約付き構造化出力を実行する。
- **呼び出し方式**: `POST /v1/chat/completions`
- **冪等性**: なし
- **事前条件 / 事後条件**: 指定モデルがプロファイルに定義されていること。成功時は結果と統計（`usage`、観測ログ記録）を返す。

#### リクエスト

| フィールド | データ型 | 必須性 | NULL可 | バリデーション・制約 | 例・備考 |
| :--- | :--- | :---: | :---: | :--- | :--- |
| `model` | 文字列 | 必須 | 不可 | プロファイル登録済みモデルID | `"default"` |
| `messages` | 配列 | 必須 | 不可 | 1件以上。各要素は `role`（`system` / `user` / `assistant`）と `content`（文字列） | `[{"role":"user","content":"..."}]` |
| `max_tokens` | 整数 | 任意 | 可 | 1 以上、プロファイル上限以下 | `512` |
| `temperature` | 数値 | 任意 | 可 | `0.0`〜`2.0` | `0.2` |
| `stream` | 真偽値 | 任意 | 不可 | 既定 `false` | `false` |
| `response_format` | オブジェクト | 任意 | 可 | `type: "json_schema"` 時は `json_schema.schema` 必須 | 構造化出力正本契約 |
| `cache_prefix` | 真偽値 | 任意 | 不可 | 拡張項目。非対応エンジンで `true` 指定時は `ERR-CAP-001` | Prefix Cache 明示要求 |
| `kv_cache_quant` | 文字列 | 任意 | 可 | 拡張項目。`"q8_0"`（既定）または `"q4_0"`（プロファイルで明示許可時のみ） | 非許可時は `ERR-CAP-001` |

#### レスポンス（非ストリーミング、`200 OK`）

| フィールド | データ型 | 必須性 | NULL可 | 意味・取り得る値 |
| :--- | :--- | :---: | :---: | :--- |
| `id` | 文字列 | 必須 | 不可 | 応答ID（`X-Request-Id` と対応可能） |
| `object` | 文字列 | 必須 | 不可 | 固定値 `"chat.completion"` |
| `created` | 整数 | 必須 | 不可 | 生成時刻（UNIX秒） |
| `model` | 文字列 | 必須 | 不可 | 実際に使用したモデルID |
| `choices` | 配列 | 必須 | 不可 | `index`, `message`（`role`, `content`）, `finish_reason` |
| `usage` | オブジェクト | 必須 | 不可 | `prompt_tokens`, `completion_tokens`, `total_tokens` |
| `x_lls` | オブジェクト | 任意 | 可 | 拡張情報: `backend`, `prefix_cache_hit`, `ttft_ms`, `decode_tok_s`, `degraded_actions`（実施した降格内容） |

---

### 5.2 契約（IF-ID: IF-002）`GET /v1/models`

- **概要**: 利用可能なモデル一覧と、ロード状態・Tier上限情報を返す。
- **冪等性**: あり
- **レスポンス（`200 OK`）**: `object: "list"`, `data[]`（`id`, `object: "model"`, `created`, `owned_by`, `x_lls: { backend, quant, loaded, context_limit }`）。

---

### 5.3 契約（IF-ID: IF-003）`POST /v1/embeddings`（Phase 1 スタブ）

- **概要**: Phase 2 での Embedding 統合に備えたAPI境界予約。
- **Phase 1 挙動**: 認証・`Host`/`Origin` 検証を通過後、常に HTTP `501 Not Implemented`（`ERR-EMB-001`）を返す。
- **冪等性**: あり

---

### 5.4 契約（IF-ID: IF-004）`GET /health`

- **概要**: ゲートウェイ生存状態、メモリ予算状況、下位モデルのロード状態を返す。
- **冪等性**: あり
- **レスポンス（`200 OK`）**: `status`（`"ok"` / `"degraded"`）, `backend`, `model_loaded`（真偽値）, `queue_depth`（整数）, `memory_budget_mb`, `memory_available_mb`, `swap_mb`（取得可能時）。

---

### 5.5 契約（IF-ID: IF-005）`GET /metrics`

- **概要**: 観測ログから集計した直近サマリ（本文情報を含まない数値指標）を返す。
- **冪等性**: あり
- **レスポンス（`200 OK`）**: `window`, `request_count`, `error_count`, `ttft_ms_p50`, `ttft_ms_p95`, `decode_tok_s_p50`, `prefix_cache_hit_rate`, `schema_valid_rate`, `oom_reject_count`, `swap_delta_mb_max`。

---

### 5.6 契約（IF-ID: IF-006）`GET /capabilities`

- **概要**: アクティブな下位エンジンがサポートする Core / Optional Capability を宣言する。
- **冪等性**: あり
- **レスポンス（`200 OK`）**:

| フィールド | データ型 | 必須性 | NULL可 | 意味・取り得る値 |
| :--- | :--- | :---: | :---: | :--- |
| `backend` | 文字列 | 必須 | 不可 | `"llama_cpp"` / `"mlx"` / `"mock"` 等 |
| `tier` | 文字列 | 必須 | 不可 | `"tier1"` / `"tier2"` / `"tier3"` |
| `core` | オブジェクト | 必須 | 不可 | 必須契約の対応状態（`chat_completions`, `models`, `health`, `capabilities`） |
| `optional` | オブジェクト | 必須 | 不可 | 任意機能の対応状態（`json_schema`, `prefix_caching`, `kv_cache_q8_0`, `kv_cache_q4_0`, `embeddings`, `lora_hot_swap`, `streaming`） |

---

## 6. 互換性・バージョン管理・変更管理

- **バージョン方式**: OpenAI互換系は URL パス `/v1/...` を維持。管理RESTおよび拡張フィールド `x_lls` は後方互換な追加のみ同一メジャー版で許容する。
- **後方互換性の範囲**: 任意レスポンス項目追加・新規 Capability フラグ追加は互換。既存必須項目の削除・型変更・エラーコードの意味変更は非互換とする。
- **変更時の影響確認**: 本書を変更する際は、[LLS-BD-001](LLS-BD-001_基本設計書.md)、[LLS-DS-001](LLS-DS-001_データ構造仕様書.md)、今後の詳細設計書（DD）および契約テストへの波及を確認する。

---

## 7. 機能テスト要件（外部契約）

具体的なテストケース・実行結果・証跡は今後のテスト計画・結果報告書（TEST）を正本とし、本書には再掲しない。

| 要件ID | 対象IF-ID | 保証すべき契約上の振る舞い | 検証観点 | 対応テストケース |
| :--- | :--- | :--- | :--- | :--- |
| TR-001 | IF-001 | JSON Schema 指定時に適合JSONまたは `ERR-SCH-001` を返す | 正常 / 異常 | 今後のTEST文書で割当 |
| TR-002 | IF-001, IF-006 | 非対応 Capability 要求時に Fail-Fast（`ERR-CAP-001`）を返す | 異常 / 契約 | 今後のTEST文書で割当 |
| TR-003 | IF-001〜IF-006 | 不正 `Host` / `Origin` を `403`（`ERR-SEC-001`）、トークン不一致を `401`（`ERR-AUTH-001`）で拒否する | セキュリティ | 今後のTEST文書で割当 |
| TR-004 | IF-001 | キュー上限超過時に `429`、メモリ予算超過時に `503` を返す | 異常 / 境界 | 今後のTEST文書で割当 |
| TR-005 | IF-003 | Phase 1 では常に `501`（`ERR-EMB-001`）を返す | 契約 / スコープ | 今後のTEST文書で割当 |
| TR-006 | IF-001 | クライアント切断時に下位推論へキャンセルが伝播する | 異常 / ライフサイクル | 今後のTEST文書で割当 |
| TR-007 | IF-005 | `/metrics` 応答にプロンプト本文・応答本文が含まれない | プライバシー | 今後のTEST文書で割当 |

---

## 8. 作成完了チェック

- [x] `document_role`、`ssot_scope`、`status`、`owner`をFrontmatterへ設定した。
- [x] 提供者・利用者、方式、データ形式、時刻、相関ID、タイムアウト・再試行を記入した。
- [x] 認証・認可の方式と権限不足時の応答を記入した（秘密情報そのものは記載していない）。
- [x] リクエスト・レスポンスの必須性、NULL可否、制約、エラー応答を記入した。
- [x] バージョン方式、互換性の範囲、変更時の影響確認を記入した。
- [x] 受信形式と保存形式を混同せず、保存後の形式はDSを参照している。
- [x] 未置換の `[ ... ]`、`YYYY-MM-DD`、サンプル固有名が残っていない。

---

## 9. 改訂履歴 (Change Log)

| 版数 | 改訂日 | 変更者 | 変更内容・変更理由 (Why) |
| :--- | :----- | :----- | :----------------------- |
| Rev.1.0 | 2026-12-27 | local-llm-stack maintainer | 新規作成（M0決定事項と `LLS-BD-001` を具体化） |
