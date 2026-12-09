## フォルダ構成

```
functions/   部分ごとのプログラム(リング認識・文字認識・通信・走行テストなど)
main/        統合したプログラム(ラズパイで python3 main.py を実行)
stamp/       ラズパイとの通信部分(メインマイコンに組み込む raspi_camera.h/.cpp と動作確認用の main.cpp。PlatformIO)
```

## GitHub への反映

ラズパイをSSHで接続してgitでコミットしただけでは、ラズパイはオフラインのためまだgithubには上がっていない。そのため、以下をpowershellで実行する

※まずは変更をcommitしておく
cd "C:\Users\ykouk\OneDrive\Desktop\Robocup\program\dot-raspi_camera"
git pull raspi main
git push


