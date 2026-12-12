## フォルダ構成

```
functions/   部分ごとのプログラム(リング認識・文字認識・通信・走行テストなど)
main/        統合したプログラム(ラズパイで python3 main.py を実行)
stamp/       ラズパイとの通信部分(メインマイコンに組み込む raspi_camera.h/.cpp と動作確認用の main.cpp。PlatformIO)
autostart/   電源を入れたら main/main.py を自動で実行する設定(install.sh / uninstall.sh)
.vscode/     F5 で実行すると自動実行を止めてから動かす設定(launch.json / tasks.json)
```

システム全体の仕様(認識・通信・メインマイコン側の処理・自動起動・設定値): [main/仕様書.md](main/仕様書.md)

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
| 再開する | `systemctl --user start raspi-camera`(再起動しても戻る) |
| 自動実行をやめる | `bash autostart/uninstall.sh` |

### VS Code で開発するとき

自動実行のプログラムがカメラや `/dev/ttyAMA0` を使ったままだと、VS Code から実行したプログラムと取り合いになる
(カメラはエラーになるが、UART はエラーが出ないまま受信データを取り合うので気づきにくい)。

- ファイルを開いて **F5**(デバッグなしなら Ctrl+F5)で実行すると、先に自動実行を止めてから動く(OpenMV IDE と同じ)。
- エディタ右上の ▷「Python ファイルの実行」では止まらないので使わない。
- 自動実行に戻すときは、ラズパイを再起動するか、「ターミナル」→「タスクの実行」→「自動実行を再開」。
  止まるのはその起動中だけなので、電源を入れ直せば必ず自動実行に戻る。

### 注意

- ラズパイ5は OS の起動と YOLO などの読み込みを待つので、電源を入れてから認識が始まるまで約45秒かかる。
  メインマイコン側(raspi_camera.cpp)は、返事が来るまで「結果なし」として扱うので、待たずに動いてよい。
- バッテリーを抜いて電源を切ると、SD カードが壊れることがある。raspi-config の Overlay File System で守れるが、
  有効な間は変更が保存されない(git のコミットも消える)ので、使うなら大会の直前だけにする。

## GitHub への反映

ラズパイをSSHで接続してgitでコミットしただけでは、ラズパイはオフラインのためまだgithubには上がっていない。そのため、以下をpowershellで実行する

※まずは変更をcommitしておく
cd "C:\Users\ykouk\OneDrive\Desktop\Robocup\program\dot-raspi_camera"
git pull raspi main
git push


