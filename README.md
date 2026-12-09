ラズパイをSSHで接続してgitでコミットしただけでは、ラズパイはオフラインのためまだgithubには上がっていない。そのため、以下をpowershellで実行する

※まずは変更をcommitしておく
cd "C:\Users\ykouk\OneDrive\Desktop\Robocup\program\dot-raspi_camera"
git pull raspi main
git push


