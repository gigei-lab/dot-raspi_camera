#include "raspi_camera.h"

static bool isValidReply(char ch) {
  return ch != 0 && strchr("hsuopyn-", ch) != nullptr;
}

// 受け取った1文字を結果にする('-' = 使っていないカメラ は 0)
static char toResult(char ch) {
  return ch == '-' ? 0 : ch;
}

void RaspiCamera::begin(HardwareSerial& ser, int8_t rxPin, int8_t txPin, uint32_t baud) {
  ser_ = &ser;
  ser_->begin(baud, SERIAL_8N1, rxPin, txPin);
}

bool RaspiCamera::update() {
  if (ser_ == nullptr) return false;
  uint32_t now = millis();

  // 合図を送る
  if (!waiting_) {
    if (now - sentAt_ < POLL_INTERVAL_MS) return false;
    while (ser_->available()) ser_->read();  // 遅れて届いた古い返事は捨てる
    ser_->write(REQUEST);
    sentAt_  = now;
    n_       = 0;
    waiting_ = true;
    return false;
  }

  // 返事を受け取る(届いている分だけ読む)
  while (n_ < 2 && ser_->available()) {
    buf_[n_++] = (char)ser_->read();
  }
  if (n_ < 2 && now - sentAt_ < REPLY_TIMEOUT_MS) return false;  // まだ待つ
  waiting_ = false;

  char beforeL = left_, beforeR = right_;
  bool beforeC = connected();
  if (n_ == 2 && isValidReply(buf_[0]) && isValidReply(buf_[1])) {
    miss_  = 0;
    left_  = toResult(buf_[0]);
    right_ = toResult(buf_[1]);
  } else if (miss_ < MAX_MISS && ++miss_ >= MAX_MISS) {
    left_  = 0;
    right_ = 0;
  }
  return left_ != beforeL || right_ != beforeR || connected() != beforeC;
}
