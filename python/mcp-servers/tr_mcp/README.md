# tr_mcp — TASK/TR 用 MCP サーバ

`tr_mcp` は、TASK プロジェクトのプラズマ輸送コード TR を **Claude Desktop / Claude Code / Cursor といった LLM クライアント**から直接操作できるようにする、Model Context Protocol (MCP) 対応のサーバです。内部では `python/trlib` (ctypes ラッパ) を薄く被せており、`libtrapi.so` を LLM の「道具箱」として差し出すイメージになります。

本ドキュメントは MCP や TR が初めての方向けに書かれています。手順に沿って進めていけば、Claude のチャット欄で「TR を RR=6.5 で初期化して 10 ステップ回して結果を教えて」とお願いするだけで、TR を動かして結果を受け取れる状態になります。

---

## 目次

1. [MCP とは何か (超ざっくり)](#1-mcp-とは何か-超ざっくり)
2. [前提条件](#2-前提条件)
3. [インストール](#3-インストール)
4. [動作確認 (smoke test)](#4-動作確認-smoke-test)
5. [Claude Desktop / Claude Code への登録](#5-claude-desktop--claude-code-への登録)
6. [使い方の例](#6-使い方の例)
7. [提供ツール一覧](#7-提供ツール一覧)
8. [FAQ / トラブルシューティング](#8-faq--トラブルシューティング)
9. [参考資料](#9-参考資料)

---

## 1. MCP とは何か (超ざっくり)

MCP (Model Context Protocol) は、Anthropic が策定した **「LLM と外部ツールをつなぐ標準プロトコル」** です。ざっくり次の図のイメージになります。

```
┌────────────────┐     JSON-RPC      ┌─────────────────────┐
│  LLM client    │ ─────────────────▶│   MCP サーバ         │
│ (Claude 等)    │◀───────────────── │ (この tr_mcp)       │
└────────────────┘                   │   init/run/...      │
                                     └────────┬────────────┘
                                              │ ctypes
                                              ▼
                                     ┌─────────────────────┐
                                     │  tr/libtrapi.so     │
                                     │  (Fortran backend)  │
                                     └─────────────────────┘
```

ポイントは次の 3 つです。

- LLM 側は「ツール」を発見して呼び出すだけで済みます。TR の中身や Fortran を知らなくても大丈夫です。
- サーバ側は標準入出力 (stdio) で JSON-RPC を待ち受けます。特別なネットワーク設定は不要です。
- 公開するツールには型付きのスキーマが付くので、LLM が引数を誤りにくくなります。

## 2. 前提条件

以下がそろっているか確認してください。

1. **Python 3.10 以上**
2. **TR の共有ライブラリ `libtrapi.so`**  

   リポジトリルートで次を実行してビルドします:

   ```bash
   make -C tr libtrapi.so
   ```

   成功すると `tr/libtrapi.so` が生成されます (Phase L-4 で整備済みです)。

3. **`mcp` パッケージ (Python MCP SDK)**  

   `pip install 'mcp>=1.2,<2'` で入ります。後述の「インストール」手順に同梱しています。

## 3. インストール

### 3.1. リポジトリ取得とライブラリビルド

```bash
git clone <task repo> task
cd task
make -C tr libtrapi.so    # 既に実行済みならスキップで OK
```

### 3.2. MCP サーバのインストール

開発用 (editable) インストールを推奨します。

```bash
cd python/mcp-servers/tr_mcp
pip install -e .
```

これで `tr-mcp` コマンドが使えるようになります。また `python -m tr_mcp.server` でも同じ機能を呼び出せます。

> **Note:** `trlib` 自体はリポジトリ同梱の pure-Python パッケージです。`PYTHONPATH` に `<repo>/python` を通すか、`server.py` が自動で親パッケージを import できるようになっているので追加インストールは不要です。

### 3.3. 仮想環境を使いたい場合 (任意)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e python/mcp-servers/tr_mcp
```

## 4. 動作確認 (smoke test)

### 4.1. ヘルプ表示

まずコマンドが通ることを確認します。

```bash
python -m tr_mcp.server --help
```

使い方と環境変数がずらっと出れば OK です。

### 4.2. 登録ツール一覧の表示

```bash
python -m tr_mcp.server --print-tools
```

以下の 13 ツールが並びます。

```
continue_run
describe_history_schema
describe_parameters
describe_state_schema
finalize
get_history
get_state
init
run
run_and_get_state
set_param
set_param_str
set_params
```

### 4.3. Python から直接叩く

`libtrapi.so` がビルド済みであれば、Python REPL で次のように動作確認できます。

```python
>>> from tr_mcp.server import handle_init, handle_run, handle_get_state
>>> handle_init()
'tr library initialized'
>>> handle_run(0)
'advanced 0 time step(s)'
>>> state = handle_get_state()
>>> state['NT'], state['NRMAX'], state['NSMAX']
(0, 50, 2)
```

`handle_*` は MCP 経由でも、テストコード内でも共通で使えるプレーンな Python 関数です。

## 5. Claude Desktop / Claude Code への登録

### 5.1. Claude Desktop の場合

設定ファイル (`claude_desktop_config.json`) に次の項目を追加します。

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Linux: `~/.config/claude-desktop/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`

```jsonc
{
  "mcpServers": {
    "task-tr": {
      "command": "python",
      "args": ["-m", "tr_mcp.server"],
      "env": {
        "PYTHONPATH": "/absolute/path/to/task/python",
        "TRLIB_PATH": "/absolute/path/to/task/tr/libtrapi.so"
      }
    }
  }
}
```

保存して Claude Desktop を再起動すると、ツール一覧に `task-tr` が並びます。

### 5.2. Claude Code の場合

CLI から追加できます。

```bash
claude mcp add task-tr -- python -m tr_mcp.server
```

環境変数を渡したい場合は `--env` を使います。

```bash
claude mcp add task-tr \
  --env PYTHONPATH=/absolute/path/to/task/python \
  --env TRLIB_PATH=/absolute/path/to/task/tr/libtrapi.so \
  -- python -m tr_mcp.server
```

### 5.3. Cursor / VS Code など

いずれも MCP 対応エディタであれば、`command` と `args` を同じ要領で書けば動きます。

## 6. 使い方の例

登録が済んだら、Claude にそのまま話しかけてください。以下はチャットプロンプトの例です。

### 6.1. いちばん簡単な例

```
TR を初期化して、1 ステップ走らせて、現在の時刻 T と plasma current AJTTOR を教えて。
```

LLM は `init → run(1) → get_state` の順にツールを呼び、`scalars.T` と `scalars.AJTTOR` の値を返してくれます (`AJT` は平行電流密度の積分で, 平衡のある計算ではプラズマ電流と一致しません)。

### 6.2. パラメータを変えて実行

```
major radius RR を 6.5 にして toroidal field BB を 5.3 にしてから 10 ステップ実行して、
safety factor Q0 がどう変化したか教えて。
```

LLM は内部で

```python
run_and_get_state(params={"RR": 6.5, "BB": 5.3}, ntmax=10)
```

のような呼び出しに変換してくれます。

### 6.3. パラメータ探索 (sweep)

```
RR を 6.0, 6.5, 7.0 の 3 点で走らせて、それぞれ 20 ステップ後の BETAN を比較して。
```

### 6.4. 利用可能パラメータの確認

```
TR で設定できるパラメータを一覧にして、輸送モデルに関係するものだけ教えて。
```

LLM は `describe_parameters` を呼び、`group == "transport"` を抽出して返してくれます。

## 7. 提供ツール一覧

| ツール | 目的 | 主な引数 |
|---|---|---|
| `init` | ライブラリ初期化 | なし |
| `set_param` | 単一パラメータ設定 | `name`, `value` (配列要素は `NAME[i]`) |
| `set_param_str` | 文字列パラメータ設定 (`KNAMEQ`) | `name`, `value` |
| `set_params` | まとめて設定 (scalar / list / dict) | `params` |
| `run` | 時間ステップ進行 | `ntmax` (default=1) |
| `get_state` | 現在の状態取得 | なし |
| `finalize` | リソース解放 | なし |
| `describe_parameters` | パラメータ一覧・型・説明 | なし |
| `continue_run` | 準備済みの計算を再準備せずに `nsteps` ステップ続ける (`tr_continue`) | `nsteps` |
| `describe_state_schema` | `get_state` の JSON schema (40 個の `scalars` の単位つき) | なし |
| `get_history` | 時間履歴 (`NGTSTP` ステップごとに 1 行, 単精度, 最大 10001 行) | `names` (省略で全列) |
| `describe_history_schema` | `get_history` の列と単位 | なし |
| `run_and_get_state` | init + set + run + get_state を一括 | `params`, `ntmax` |

### 続きの計算 (`continue_run`) とパラメータのクラス

`continue_run(nsteps)` は準備済みの計算を再準備せずに `nsteps` ステップ進めます. 前回の `run` / `continue_run` 以降に設定した
**制御パラメータ** (`describe_parameters` の `class` が 1: `RIPE`, `PNBTOT`, `PICTOT`, `PECTOT`, `PLHTOT`, `NTEQIT`, `TPRST`) は
最初のステップから効き, `NT`・`T`・履歴は続きます. **構造パラメータ** (`class` 0: ほかのすべての名前と `eq:` 名, -1 は未知) を設定した
あとは拒否され (エラー文字列に `[failure: kind=REFUSED ...]` と最後に設定した名前が入ります), 次の `run` が再準備します.
準備前・失敗した計算のあとも拒否されます (負のステップ数は `trlib` が呼び出しの前に記録なしで拒否します). `continue_run(0)` は検査だけで何もしません. `run(0)` は
ステップを進めませんがループの出口で `RIPS = RIPE` になるため, その前に設定した電流ランプが失われます (`run(0)` を設定と実行の間の
動作確認に使わないでください). 複数回に分けた計算は 1 回の計算とビット単位では一致しません. `NT` は呼び出しをまたいで続くので,
`NTEQIT` などの周期は準備からの数え方です. 呼び出しが `NTEQIT` の再計算で終わるとき, 履歴の最終行の q(0) は再計算の前の値
(`tr2` の表示と同じ), スカラー `Q0` は再計算後の値です. 切れ目の次の行の `WPDOT`, `TAUE2`, `H98Y2` は 1 回の計算とずれます
(状態には影響しません). 詳細は `python/trlib/README.md`.

### 出力の名前引きと時間履歴 (`get_state`, `get_history`)

`get_state` の `scalars` は TR が計算する 40 個の全体量 (`WPT`, `PNFT`, `PINT`, `QF`, `RIP`, `AJTTOR` など) を返し, `describe_state_schema` が
各量の単位と意味を示します (電力 MW, 電流 MA, エネルギー MJ). 出力パワー `POUT` とその 6 個の内訳 (MW): `PLST` (端を通る伝導・対流),
`PCXT` (荷電交換), `PIET` (電離), `PRBT` (制動放射), `PRCT` (サイクロトロン放射. `MDLPR` が 1 か 2 のとき以外は 0), `PRLT` (線放射) と,
電子のエネルギー方程式が受け取る放射損失 `PRSUMT` も含まれ, `get_history` にも同じ 8 個の列があります (task-web-client #303).
`get_history(names)` は時間履歴を, `NGTSTP` ステップごとに 1 行
(既定 2, 最初の行は t = 0) 返します. 値は**単精度**で, 履歴は **`NTM` = 10001 行**で止まります (TR は黙って記録をやめ,
戻り値の `full` が真になります): 長い計算では steps / `NGTSTP` が 10001 未満になるよう `NGTSTP` を設定してください.
`describe_history_schema` が列ごとの単位を示します. 負の温度 (`TR_CHECK`) や有限でない状態 (`NONFINITE`) で失敗した計算の履歴は
最後に記録されたステップで終わり, 準備に失敗した計算は行を残しません. `MODELG` 9 で EQ の再計算で終わるステップの行は再計算前の `Q0` を
持ちます. ハンドルを開くかパラメータを書き込んでから 1 ステップ以上の `run` か `continue_run` を行うまで, `get_state` と `run_and_get_state` は
スカラーとして `T` だけを返し, ハンドルの最初の準備が成功するまでは何も返しません (詳しくは `describe_state_schema`,
`describe_history_schema`).

## 8. FAQ / トラブルシューティング

### Q1. `libtrapi.so not found` と言われます

- `make -C tr libtrapi.so` を実行したかご確認ください。
- ビルド後、`ls tr/libtrapi.so` で `.so` が存在することを確認してください。
- それでもダメなら、環境変数 `TRLIB_PATH` に絶対パスを明示してください。

```bash
export TRLIB_PATH=/absolute/path/to/task/tr/libtrapi.so
```

### Q2. `ModuleNotFoundError: No module named 'trlib'` と言われます

- `PYTHONPATH` にリポジトリの `python/` ディレクトリを追加してください。

```bash
export PYTHONPATH=/absolute/path/to/task/python:$PYTHONPATH
```

- Claude Desktop から起動する場合は、`claude_desktop_config.json` の `env` に同じ値を書いてください。

### Q3. `ModuleNotFoundError: No module named 'mcp'` と言われます

- MCP SDK が入っていません。`pip install 'mcp>=1.2,<2'` を実行してください。
- 仮想環境を使っている場合は、その環境の Python が LLM クライアント側から使われているかも確認してください。

### Q4. `invalid parameter: ...` が返ってきました

- `describe_parameters` で名前を確認してください。名前の大小は区別されます。
- 配列要素は 1-origin です。`PN[0]` は無効で、`PN[1]` から始まります。

### Q5. `calculation failed: ...` と返ってきました

- 入力値 (特に `NSMAX`, `PN`, `PT`, `DT`) の整合性が崩れていないかご確認ください。
- `finalize` してから `init` し直すとクリーンな状態に戻せます。

### Q6. 複数のサーバプロセスを同時起動できますか

TR の Fortran 側は COMMON-block 単一状態なので、1 プロセス = 1 インスタンスが原則です。どうしても同時起動したい場合はプロセス毎に別ディレクトリ / 別 Python プロセスで立ち上げてください (仮想メモリ空間が分離されます)。

### Q7. ログはどこで確認できますか

MCP サーバの標準エラー出力が LLM クライアントに渡ります。Claude Desktop なら「開発者ツール」相当のログビューア、Claude Code なら実行ターミナルで確認できます。

Fortran 側の `WRITE(6,...)`（unit 6 = fd 1）も同じ標準エラー出力に流れます。stdio サーバでは fd 1 が JSON-RPC の送信パイプなので、`main()` がサーバ構築の直前に共有モジュール `python/_fd_isolation.py` で fd 1 を stderr に付け替えています（#227 / #257 / #263）。端末で手動起動したときや `2>&1` で stdout と stderr が同じファイルになっているときは、unit 6 の出力は捨てられ、その旨の警告が stderr に 1 行出ます（同一ファイルの判定は `fstat` の inode によるので、パイプやコンソールに inode が無い Windows では判定されず、fd 1 は通常どおり stderr に向きます）。ライブラリの出力を残したい場合は stderr を別に渡してください（例: `python -m tr_mcp.server 2>server.log`）。

## 9. 参考資料

- MCP spec: <https://modelcontextprotocol.io/>
- Python MCP SDK: <https://github.com/modelcontextprotocol/python-sdk>
- trlib 本体の README: [`../../trlib/README.md`](../../trlib/README.md)
- TR ライブラリ設計書: `docs/superpowers/specs/2026-04-17-tr-library-design.md`
- MCP 共通設計計画: `docs/superpowers/plans/2026-04-18-module-mcp-servers.md`

問題・改善提案は PR / Issue でお願いします。後続の `ti_mcp` / `wr_mcp` / `wrx_mcp` / `fp_mcp` はこの実装をコピーするだけで揃う設計になっています。
