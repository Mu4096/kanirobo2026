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
| センサーの読みを表示し続ける（1個ずつ白に載せて順番と感度を確かめる） | `.venv/Scripts/mpremote run tools/sensor_monitor.py` |
| モーターが回らない原因の切り分け（車輪を浮かせ、駆動用電源を入れてから） | `.venv/Scripts/mpremote run tools/motor_test.py` |

## モーター試験を PC から抜いて行う

1. 試験を Pico に `main.py` として書き込む：`.venv/Scripts/mpremote cp tools/motor_test.py :main.py`
2. USB を抜き、車輪を浮かせて機体の電源を入れる。スマホで動画を撮っておくと後で確かめやすい。
3. 5秒後に始まり、電源を入れてから約50秒で終わる。LED の点滅回数で段階がわかる。

   | 点滅 | 段階 | 見ること |
   |---|---|---|
   | 1回 | 左輪を 30%→100% まで8段で上げ、そのあと後退 90% | 何回目の短い光で回り始めたか（1回目=30%、8回目=100%）。後退で回ったか |
   | 2回 | 右輪を同じように | 同上 |
   | 3回 | 両輪をいきなり 80%、次に 92% | 回ったか |
   | 4回 | 両輪を 0.5 秒かけて 92% まで上げる | 回ったか |
   | 5回 | その場旋回（左前進・右後退 80%） | 回ったか |

   終わると LED が点きっぱなしになる。途中で最初からやり直すような動きをしたら、Pico が再起動している（電源の電圧低下の可能性が高い）。
4. 電源を切って PC につなぎ、ログを見る：`.venv/Scripts/mpremote cat :motor_test_log.txt`
5. 走行プログラムを戻す：`.venv/Scripts/mpremote cp kanirobo_main_01.py :main.py + rm :motor_test_log.txt`

ログに「終了」があると、PC につなぎ直しても試験は再び走らない。もう一度試すときは `.venv/Scripts/mpremote rm :motor_test_log.txt` でログを消す。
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
