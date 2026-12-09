# ArcADVtools · 敘事工坊

[English](README.md) · **日本語** · [繁體中文](README.zh-TW.md)

[![CI](https://github.com/iamd51/ArcADVtools/actions/workflows/ci.yml/badge.svg)](https://github.com/iamd51/ArcADVtools/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**分岐のあるゲーム（ADV／ビジュアルノベル／RPG）向けの、ローカルファーストなシナリオ・ルート設計ツールです。MCP サーバーを内蔵しており、Grok Build などの AI エージェントが文章のアウトラインを「実際に遊べて、検証済みのルートマップ」に変換できます。**

シナリオライターは文書で物語を組み立て、プログラマーはフラグや条件付きのノードグラフを必要とし、外部の制作会社は分岐をクリックして確かめたい。ArcADVtools は章・分岐・本文・開発スクリプト・キャラクター・場所・フラグ・素材を、ひとつの持ち運べるプロジェクトにまとめます。

![ルートマップエディタ](docs/screenshots/route-map.png)

> **日本語・英語・繁体字中国語の UI に対応。** 初回起動時は OS の言語に合わせて表示され、**設定 → Language** からいつでも切り替えられます。プロジェクトの内容が自動翻訳されることはありません。`docs/` 以下の詳細な設計資料は中国語です。

## できること

- **ルートマップ** — 9 種類のノード（シーン、選択肢、条件判定、戦闘、ミニゲーム、カットシーン、合流点、エンディング、設計メモ）、条件付きリンク、ノード開始／完了時のフラグ変更、ルートの絞り込み、フローチェック（行き止まり・到達できないエンディング・ループ・未定義フラグ）。
- **アウトライン → ルートマップ** — 章のアウトライン（`## 章`／`### 節`。`**登場人物：**`、`**時間：**`、`**場所：**`、`**敵：**` などの項目は日本語・英語・中国語のどれでも可）、Mermaid フローチャート、Notion のページ全体を貼り付けると、作成される章・ノード・登場人物・戦闘をプレビューしてから、自動レイアウト（ELK）で配置します。
- **試遊モード** — 同じキャンバス上でルートをたどれます。カメラが現在のノードを追い、選べる選択肢が光り、フラグと条件が実際に評価され、選べない選択肢には理由が表示されます。書き出した**オフライン HTML** にも同じ試遊モードがあり、制作会社はファイルひとつで、何もインストールせずに分岐を確認できます。
- **MCP による AI エージェント連携** — [Model Context Protocol](https://modelcontextprotocol.io) サーバーを内蔵。Grok Build、Codex、Claude などのエージェントがプロジェクトを読み、アウトラインを取り込み、既存ルートを編集し、**試遊エンジンで全分岐を検証**できます。書き込みは必ずプレビューを経てバックアップされ、エディタに即座に反映され、ワンクリックで元に戻せます。
- **制作向け機能** — リッチテキストの本文と構造化された開発スクリプト、ノードごとの履歴、自動バックアップと安全な復旧、非破壊の画像注釈、HTML／PDF／XLSX 書き出し、Google スプレッドシートへの一方向公開、Figma 受信プラグイン。

| アウトライン取り込みのプレビュー | 試遊モード |
| --- | --- |
| ![取り込みプレビュー](docs/screenshots/import-preview.png) | ![試遊モード](docs/screenshots/play-mode.png) |
| **エージェントの編集が即座に反映（元に戻せる）** | **制作会社向けのオフライン HTML 試遊** |
| ![エージェントによる編集](docs/screenshots/agent-live-edit.png) | ![オフライン HTML](docs/screenshots/offline-html-play.png) |

## アウトラインの書き方（日本語）

```markdown
## 第1章：怪事
**登場人物：** 主人公、鈴蘭
### 1-1 依頼
**時間：** 深夜
**場所：** 薬屋
鈴蘭が依頼を持ち込み、二人は薬屋へ向かう。
### 1-2 薬屋の襲撃
**敵：** 騒ぐ怪異
（戦闘）
```

`##` が章、`###` がシーンノードになります。`**敵：**` や `（戦闘）` のある節のあとには戦闘ノード（「戦闘：騒ぐ怪異」）が自動で追加されます。

## Grok で使う

Grok Build は MCP にネイティブ対応しています。ArcADVtools を起動し、**設定 → AI エージェント連携（MCP）** を「閲覧のみ」か「編集可」にしてから：

```bash
grok mcp add --transport http arcadvtools http://127.0.0.1:47653/mcp
grok mcp list   # または Grok Build のセッション内で /mcps
```

Grok への依頼例：

- *「`outline.md` を読んで ArcADVtools のルートマップにして。プレビューを見せて、私が確認したらインポートして。」*
- *「今のプロジェクトで explore_routes を実行して、到達できないエンディングと、絶対に選べない選択肢を教えて。」*
- *「SC010 のあとに『見知らぬ人についていく／残る』の選択肢を追加して、`followed` フラグを立て、ED02 の条件にして。先にプレビューして。」*

![Grok Build プリセット付きの MCP 設定](docs/screenshots/mcp-grok-build.png)

### MCP ツール

| ツール | 権限 | 用途 |
| --- | --- | --- |
| `get_project_overview`, `get_route`, `get_node`, `search`, `validate_flow` | 閲覧 | プロジェクト、ルート、登場人物、フラグを把握する |
| `preview_import` → `commit_import` | 閲覧 → 編集 | 構造化した構成案、またはアウトライン／Mermaid テキストを新しい章にする |
| `preview_changes` → `apply_changes` | 閲覧 → 編集 | 一括編集：ノード・リンク・フラグ・変数の追加／更新／削除 |
| `simulate_route` | 閲覧 | 指定した選択で 1 ルートを試遊し、各ステップ・フラグの変化・停止地点を報告 |
| `explore_routes` | 閲覧 | 全分岐とフラグ状態を幅優先で探索：到達できる／できないエンディング、行き止まり、選べない選択肢、目標までの最短経路 |

安全設計：サーバーはローカル専用（Host／Origin チェック）で初期状態は無効、閲覧と編集の 2 段階があります。プレビューなしで既存の内容が書き換わることはなく、書き込みのたびにバックアップを取り 1 トランザクションで実行します。プレビュー後に人が編集していれば古いプレビューは拒否され、編集されたノードには「AI 編集前／後」の履歴が残ります。検証ツールはキャンバスやオフライン HTML と**同じ JavaScript 試遊エンジン**で動くため、エージェントと人が同じルールで確認できます。詳細：[docs/mcp.md](docs/mcp.md)（中国語）。

ローカルコマンドしか起動できないクライアント（Claude Desktop など）は、同梱の stdio ブリッジ `ArcADVtools-mcp.exe` を使えます。

## はじめかた

**Windows（推奨）** — インストーラーをビルドしてインストール・起動します（配布先に Python や Node は不要）：

```powershell
.\packaging\build_windows.ps1            # 初回は -InstallInnoSetup を付ける
# → packaging\installer\ArcADVtools-Setup-0.1.8.exe
```

インストーラーはまだコード署名されていないため、初回起動時に SmartScreen が表示されることがあります（「詳細情報 → 実行」）。

**開発環境** — Python 3.11 以上、Node.js 20 以上：

```bash
python -m pip install -r backend/requirements.txt
npm install && npm --prefix frontend install
npm run dev          # API :8000、Web :5173（MCP は http://127.0.0.1:8000/mcp）
```

## 構成

- **フロントエンド**：React、TypeScript、Vite、React Flow、Tiptap、Zustand、elkjs。UI の翻訳は [`frontend/src/locales/`](frontend/src/locales)。
- **バックエンド**：FastAPI、SQLAlchemy、SQLite（Alembic マイグレーション）、Pillow、openpyxl、Playwright（PDF）。
- **デスクトップ版**：PyInstaller + pywebview（WebView2）+ Inno Setup。
- **プロジェクト**は持ち運べる `.storyproject` フォルダ（マニフェスト、SQLite データベース、相対パスの素材）。バックアップは `.storyzip`。
- **MCP サーバー**：依存ライブラリなしの JSON-RPC（Streamable HTTP、`/mcp`）と stdio ブリッジ。
- **試遊エンジン**：キャンバス・オフライン HTML・エージェントの検証ツールで共有するひとつの ES モジュール。

## テスト

```bash
npm test               # バックエンド／デスクトップ 69 件、試遊エンジン 3 件、本番ビルド
npm run test:e2e       # Playwright による E2E 19 件（言語切り替えを含む）
```

## ライセンス

[MIT](LICENSE)
