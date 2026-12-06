# かにロボ 2026（越後本ズワイガニロボコン）

Pico 互換機と MicroPython で動く、カニ型ロボットの自律走行プログラム。

## ファイル

| ファイル | 中身 |
|---|---|
| `kanirobo_main_01.py` | 走行プログラム本体。Pico には `main.py` という名前で書き込む |
| `かにロボプログラム.txt` | プログラムの仕様書・操作ガイド（配線、調整項目、トラブルの切り分け） |
| `越後本ズワイガニロボコン - NIKST(サイエンスサーカス).html` と `_files/` | 大会ページの保存。ルールブック（2025年度版。2026年の第5回も変更なし）と第5回の募集要項は `_files/` 内の画像 |

ルールブックの画像は `_files/image(6).jpg`〜`image(11).jpg`、募集要項は `image.jpg` と `image(1).jpg`。

## 初めての準備

PowerShell でこのフォルダに移動し、次を1回だけ実行する。

```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1
```

`.venv`（開発ツール）と `typings`（エディタ補完用の MicroPython 型情報）ができる。VS Code でフォルダを開き、推奨拡張機能（Python、Ruff、MicroPico）を入れる。

## よく使う操作

VS Code の「ターミナル → タスクの実行」から選べる（`.vscode/tasks.json`）。コマンドで打つ場合は次のとおり。

| やりたいこと | コマンド |
|---|---|
| MicroPython としてコンパイルできるか、書き方の確認 | VS Code で Ctrl+Shift+B |
| Pico で試走（保存せずに実行。Ctrl+C で停止） | `.venv/Scripts/mpremote run kanirobo_main_01.py` |
| 電源投入で走るように書き込む | `.venv/Scripts/mpremote cp kanirobo_main_01.py :main.py` |
| センサー値を表示（左端→右端） | VS Code のタスク「センサー値を表示」 |
| モーターが回らない原因の切り分け（車輪を浮かせ、駆動用電源を入れてから） | `.venv/Scripts/mpremote run tools/motor_test.py` |
| Pico のシェルにつなぐ（Ctrl+] で抜ける） | `.venv/Scripts/mpremote repl` |

試走の前に、車輪を浮かせてサーボの可動範囲を空けておく（仕様書の「2 最初の起動と停止」）。

仕様書は Thonny を使う前提で書かれているが、このプロジェクトでは Thonny の代わりに mpremote を使う。読み替えは次のとおり。

| 仕様書（Thonny） | mpremote |
|---|---|
| F5 で実行 | `mpremote run kanirobo_main_01.py` |
| 停止ボタン／シェルで Ctrl+C | 実行中のターミナルで Ctrl+C |
| 「名前を付けて保存」で Pico に main.py として保存 | `mpremote cp kanirobo_main_01.py :main.py` |
| シェルにコードを入力 | `mpremote repl`、または `mpremote exec "コード"` |
| シェルの「走行異常:」の表示 | `mpremote run` を実行しているターミナルに出る |
