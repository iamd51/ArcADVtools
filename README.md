# ArcADVtools · 敘事工坊

**English** · [日本語](README.ja.md) · [繁體中文](README.zh-TW.md)

[![CI](https://github.com/iamd51/ArcADVtools/actions/workflows/ci.yml/badge.svg)](https://github.com/iamd51/ArcADVtools/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**A local-first story route planner for branching games (ADV / visual novels / RPGs) — and an MCP server that lets AI agents like Grok Build turn a written outline into a playable, verified route map.**

Writers plan stories in documents; programmers need a node graph with flags and conditions; vendors want to click through a branch to check it. ArcADVtools keeps all of that in one portable project: chapters, branches, prose, dev scripts, characters, locations, flags and assets.

![Route map editor](docs/screenshots/route-map.png)

> **English, Japanese and Traditional Chinese interface.** ArcADVtools follows your system language on first launch; switch any time under **Settings → Language**. Your project content is never auto-translated. The in-depth design docs under `docs/` are in Chinese.

## What it does

- **Visual route map** — nine node types (scene, player choice, condition, battle, mini-game, cutscene, junction, ending, design note), conditional edges, flag effects on enter/exit, route focus filters and flow validation (dead ends, unreachable endings, cycles, undefined flags).
- **Outline → route map** — paste a chapter outline (`## Chapter` / `### Section`, with `**Characters:**`, `**Time:**`, `**Location:**`, `**Enemies:**` fields in English, Japanese or Chinese), Mermaid flowcharts, or a whole Notion page. ArcADVtools previews the chapters, nodes, cast and battles it will create, then builds and auto-lays them out (ELK layered layout).
- **Play mode** — walk a route on the same canvas: the camera follows the current node, available choices glow, flags and conditions are evaluated for real, and blocked choices explain why. The exported **offline HTML** has the same play mode, so a vendor can open one file and check a branch without installing anything.
- **AI agents over MCP** — a built-in [Model Context Protocol](https://modelcontextprotocol.io) server lets Grok Build, Codex, Claude and other agents read the project, import outlines, edit existing routes and **verify every branch with the play engine**. Every write is previewed first, backed up, and appears live in the editor with one-click undo.
- **Production tooling** — rich-text prose and structured dev scripts, node revision history, automatic backups and safe recovery, non-destructive image annotations, exports to HTML / PDF / XLSX, one-way Google Sheets publishing and a Figma receiver plugin.

| Outline import preview | Play mode |
| --- | --- |
| ![Import preview](docs/screenshots/import-preview.png) | ![Play mode](docs/screenshots/play-mode.png) |
| **An agent edit appears live, with undo** | **Flow check: dead ends, unreachable nodes, undefined flags** |
| ![Agent live edit](docs/screenshots/agent-live-edit.png) | ![Flow check](docs/screenshots/flow-check.png) |

## Languages

| | UI | Outline import labels | Example |
| --- | --- | --- | --- |
| English | ✓ | `Characters` `Time` `Location` `Enemies` `(Battle)` | `**Characters:** Hero, Lily` |
| 日本語 | ✓ | `登場人物` `時間` `場所` `敵` `（戦闘）` | `**登場人物：** 主人公、鈴蘭` |
| 繁體中文 | ✓ | `登場角色` `時間` `地點` `戰鬥敵人` `（戰鬥）` | `**登場角色：** 主角、鈴蘭` |

UI strings live in [`frontend/src/locales/`](frontend/src/locales) (`en.ts`, `ja.ts`); the Traditional Chinese source text doubles as the translation key, so adding a language is one new dictionary file plus an entry in [`frontend/src/i18n.ts`](frontend/src/i18n.ts). Flow-check results from the backend carry structured parameters, so they are shown in the active language as well.

## Build with Grok

Grok Build supports MCP natively. With ArcADVtools running and **Settings → AI agent connection (MCP)** set to *read* or *write*:

```bash
grok mcp add --transport http arcadvtools http://127.0.0.1:47653/mcp
grok mcp list   # or /mcps inside a Grok Build session
```

Then ask Grok things like:

- *"Read `outline.md`, turn it into an ArcADVtools route map, preview it, and import it after I confirm."*
- *"Run explore_routes on the current project and tell me which endings are unreachable and which choices can never be picked."*
- *"After SC010, add a choice: follow the stranger or stay; set the `followed` flag and make ED02 require it. Preview first."*

![MCP settings with the Grok Build preset](docs/screenshots/mcp-grok-build.png)

### MCP tools

| Tool | Access | Purpose |
| --- | --- | --- |
| `get_project_overview`, `get_route`, `get_node`, `search`, `validate_flow` | read | Understand the project, its routes, cast and flags |
| `preview_import` → `commit_import` | read → write | Turn a structured plan or outline / Mermaid text into new chapters |
| `preview_changes` → `apply_changes` | read → write | Batch edits: add / update / delete nodes and edges, flags, variables |
| `simulate_route` | read | Play one route with given choices; report each step, flag change and where it stops |
| `explore_routes` | read | Breadth-first search over every branch and flag state: reachable / unreachable endings, dead ends, choices that can never be picked, shortest path to a goal |

Safety model: the server is local-only (Host / Origin checks), off by default, and has read-only and write levels. Writes never touch existing content without a preview; every write takes a backup and runs in one transaction; stale previews are refused if a human edited the project in between; edited nodes keep "before / after AI" revisions. The verification tools run the **same JavaScript play engine** as the canvas and the offline HTML, so agents and humans see identical rules. Details: [docs/mcp.md](docs/mcp.md).

Clients that only launch local commands (e.g. Claude Desktop) can use the bundled stdio bridge `ArcADVtools-mcp.exe`.

## Getting started

**Windows (recommended)** — build the installer, then install and run it (no Python or Node needed on the target machine):

```powershell
.\packaging\build_windows.ps1            # add -InstallInnoSetup the first time
# → packaging\installer\ArcADVtools-Setup-0.1.8.exe
```

The installer is not code-signed yet; on first launch Windows may show SmartScreen ("More info → Run anyway").

**Development** — Python 3.11+, Node.js 20+:

```bash
python -m pip install -r backend/requirements.txt
npm install && npm --prefix frontend install
npm run dev          # API on :8000, web on :5173 (MCP at http://127.0.0.1:8000/mcp)
```

On Windows you can also double-click `啟動敘事工坊.bat`, which installs dependencies, builds the frontend and opens the desktop window.

## Architecture

- **Frontend**: React, TypeScript, Vite, React Flow, Tiptap, Zustand, elkjs.
- **Backend**: FastAPI, SQLAlchemy, SQLite (Alembic migrations), Pillow, openpyxl, Playwright (PDF).
- **Desktop**: PyInstaller + pywebview (WebView2) + Inno Setup.
- **Projects** are portable `.storyproject` folders (manifest, SQLite database, relative assets); `.storyzip` for backups.
- **MCP server**: dependency-free JSON-RPC over Streamable HTTP at `/mcp` ([backend/app/mcp_server.py](backend/app/mcp_server.py)), plus a stdio bridge ([backend/mcp_stdio.py](backend/mcp_stdio.py)).
- **Play engine**: one ES module ([backend/app/playthrough_engine.mjs](backend/app/playthrough_engine.mjs)) shared by the canvas, the offline HTML export and the agent verification tools.

More: [architecture](docs/architecture.md) · [design decisions](docs/decisions.md) · [MCP guide](docs/mcp.md) · [release notes](docs/releases/v0.1.8.md) (Chinese).

## Tests

```bash
npm test               # 69 backend/desktop tests, 3 play-engine tests, production build
npm run test:e2e       # 19 Playwright end-to-end flows (incl. language switching)
npm run test:performance
```

CI runs the API tests, production build and browser tests on every pull request, then builds and installs the Windows installer.

## License

[MIT](LICENSE)
