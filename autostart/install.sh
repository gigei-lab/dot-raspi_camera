#!/usr/bin/env bash
# 電源を入れたら main/main.py を自動で実行するようにする(OpenMV の main.py と同じ動き)
#
# 使い方(ラズパイで、sudo は付けずに実行する。必要なところだけスクリプトが sudo を使う)
#   bash autostart/install.sh
#
# ユーザーのサービス(systemctl --user)として登録するので、止める・再開するときに
# パスワードはいらない。VS Code の F5 で実行すると自動で止まる(.vscode/launch.json)。
set -euo pipefail

SERVICE=raspi-camera
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MAIN_DIR="$REPO_DIR/main"
UNIT_DIR="$HOME/.config/systemd/user"

if [ "$(id -u)" -eq 0 ]; then
  echo "sudo を付けずに実行してください: bash autostart/install.sh" >&2
  exit 1
fi
if [ ! -f "$MAIN_DIR/main.py" ]; then
  echo "$MAIN_DIR/main.py が見つかりません" >&2
  exit 1
fi

# 使う Python: リポジトリに仮想環境があればそちら、なければシステムの python3
if [ -x "$REPO_DIR/.venv/bin/python" ]; then
  PYTHON="$REPO_DIR/.venv/bin/python"
elif [ -x "$REPO_DIR/venv/bin/python" ]; then
  PYTHON="$REPO_DIR/venv/bin/python"
else
  PYTHON="$(command -v python3)"
fi

# カメラ(video)・UART(dialout)・GPIO(gpio)を使えるようにする
NEED_REBOOT=0
for group in video dialout gpio; do
  if getent group "$group" > /dev/null && ! id -nG "$USER" | grep -qw "$group"; then
    sudo usermod -aG "$group" "$USER"
    NEED_REBOOT=1
  fi
done

# ログインしていなくても、電源を入れたらユーザーのサービスが動くようにする
if [ "$(loginctl show-user "$USER" -p Linger --value 2> /dev/null)" != "yes" ]; then
  sudo loginctl enable-linger "$USER"
fi

mkdir -p "$UNIT_DIR"
cat > "$UNIT_DIR/$SERVICE.service" << EOF
[Unit]
Description=dot-raspi_camera main.py (電源を入れたら自動で実行)
# 落ちて再起動を繰り返しても、あきらめずに動かし続ける
StartLimitIntervalSec=0

[Service]
WorkingDirectory=$MAIN_DIR
ExecStart="$PYTHON" "$MAIN_DIR/main.py"
# print をすぐログに出す
Environment=PYTHONUNBUFFERED=1
# 落ちたら3秒後に自動でやり直す(大会中に止まったままにならないように)
Restart=always
RestartSec=3

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable "$SERVICE"
systemctl --user restart "$SERVICE"

echo
echo "登録しました: $SERVICE (Python: $PYTHON)"
echo "  状態を見る : systemctl --user status $SERVICE"
echo "  ログを見る : journalctl --user-unit $SERVICE -f"
echo "  止める     : systemctl --user stop $SERVICE   (VS Code の F5 なら自動で止まる)"
echo "  再開する   : systemctl --user start $SERVICE  (再起動しても戻る)"
if [ "$NEED_REBOOT" -eq 1 ]; then
  echo
  echo "グループを追加したので、一度ラズパイを再起動してください: sudo reboot"
fi
