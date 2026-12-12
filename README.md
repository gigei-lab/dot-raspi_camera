## フォルダ構成

```
functions/   部分ごとのプログラム(リング認識・文字認識・通信・走行テストなど)
main/        統合したプログラム(ラズパイで ~/myenv/bin/python main.py を実行。リングの調整用に ring_tune.py)
stamp/       ラズパイとの通信部分(メインマイコンに組み込む raspi_camera.h/.cpp と動作確認用の main.cpp。PlatformIO)
autostart/   電源を入れたら main/main.py を自動で実行する設定(install.sh / uninstall.sh)
.vscode/     F5 で実行すると自動実行を止めてから動かす設定(launch.json / tasks.json)
```

システム全体の仕様(認識・通信・メインマイコン側の処理・自動起動・設定値): [main/仕様書.md](main/仕様書.md)

プログラムの動きと、コグニティブ(リング)・文字の被災者を見つける方法のかんたんな説明: [main/認識の仕組み.md](main/認識の仕組み.md)

## 電源を入れたら自動で実行する(OpenMV の main.py と同じ動き)

ラズパイで一度だけ次を実行する(sudo は付けない。必要なところだけスクリプトが sudo を使う)。

```bash
cd ~/git_program
bash autostart/install.sh
```

これで電源を入れると `main/main.py` が動く。落ちても3秒後に自動でやり直す。
カメラの映像が3秒届かないとき(ケーブルの接触不良など)も、`main.py` が終了して同じようにやり直す。
`main/main.py` を書き換えたら、再起動するか `systemctl --user restart raspi-camera` で反映される(install.sh をもう一度実行する必要はない)。

| やりたいこと | コマンド |
|---|---|
| 動いているか見る | `systemctl --user status raspi-camera` |
| print の出力(ログ)を見る | `journalctl --user-unit raspi-camera -f` |
| 止める | `systemctl --user stop raspi-camera` |
| 再開する | `systemctl --user start raspi-camera` |
| 電源を入れても動かないようにする | `systemctl --user disable --now raspi-camera`(タスク「自動実行を無効にする」) |
| 電源を入れたら動くように戻す | `systemctl --user enable raspi-camera`(タスク「自動実行を有効にする」) |
| 自動実行の登録を消す | `bash autostart/uninstall.sh` |

### VS Code で開発するとき

自動実行のプログラムがカメラや `/dev/ttyAMA0` を使ったままだと、VS Code から実行したプログラムと取り合いになる
(カメラはエラーになるが、UART はエラーが出ないまま受信データを取り合うので気づきにくい)。

- ファイルを開いて **F5**(デバッグなしなら Ctrl+F5)で実行すると、先に自動実行を止めてから動く(OpenMV IDE と同じ)。
- エディタ右上の ▷「Python ファイルの実行」では止まらないので使わない。
- 自動実行に戻すときは、ラズパイを再起動するか、「ターミナル」→「タスクの実行」→「自動実行を再開」。
  止まるのはその起動中だけなので、自動実行が有効なら、電源を入れ直せば自動実行に戻る。
- 電源を入れ直しても動かないようにしたいときは、タスク「自動実行を無効にする」。戻すときは「自動実行を有効にする」。
- 今(2026-12-13)はラズパイを外部電源にして、カメラ2台で自動実行している。電圧不足を減らすため CPU は 1.5GHz・1コア。電源の設定は main/仕様書.md の 6・7章を参照。

### 注意

- ラズパイ5は OS の起動と YOLO などの読み込みを待つので、電源を入れてから認識が始まるまで約45秒かかる。
  メインマイコン側(raspi_camera.cpp)は、返事が来るまで「結果なし」として扱うので、待たずに動いてよい。
- バッテリーを抜いて電源を切ると、SD カードが壊れることがある。raspi-config の Overlay File System で守れるが、
  有効な間は変更が保存されない(git のコミットも消える)ので、使うなら大会の直前だけにする。

## GitHub への反映

ラズパイはインターネットにつながっていないので、ラズパイでコミットしただけでは GitHub には上がらない。
ラズパイで変更をコミットしてから、Windows の PowerShell で次を実行する。

```powershell
cd "C:\Users\ykouk\OneDrive\Desktop\Robocup\program\dot-raspi_camera"
git pull raspi main
git push
```

タグ(例: 安定動作版の `v1.0`)も上げるときは、続けて `git fetch raspi --tags` → `git push origin --tags`。

