#!/usr/bin/env bash
# 電源を入れたときの main/main.py の自動実行をやめる
# 使い方(ラズパイで、sudo は付けずに実行する)
#   bash autostart/uninstall.sh
set -euo pipefail

SERVICE=raspi-camera
UNIT_FILE="$HOME/.config/systemd/user/$SERVICE.service"

systemctl --user disable --now "$SERVICE" 2> /dev/null || true
rm -f "$UNIT_FILE"
systemctl --user daemon-reload

echo "自動実行をやめました: $SERVICE"
echo "(install.sh で追加したグループと linger の設定はそのまま残しています)"
