## フォルダ構成

```
functions/   部分ごとのプログラム(リング認識・文字認識・通信・走行テストなど)
main/        統合したプログラム(ラズパイで python3 main.py を実行)
stamp/       main/ に対応する M5StampS3 のプログラム(PlatformIO)
```

## GitHub への反映

ラズパイをSSHで接続してgitでコミットしただけでは、ラズパイはオフラインのためまだgithubには上がっていない。そのため、以下をpowershellで実行する

※まずは変更をcommitしておく
cd "C:\Users\ykouk\OneDrive\Desktop\Robocup\program\dot-raspi_camera"
git pull raspi main
git push


