// ラズパイ(カメラ2台)から左右の認識結果を UART で受け取る
// メインマイコンのプログラムに組み込んで使う(raspi_camera.h / raspi_camera.cpp をコピーする)
//
// 通信の流れ
//   1. メインマイコン → ラズパイ : 合図 'A' を1文字送る
//   2. ラズパイ → メインマイコン : 左右のカメラの最新の結果をまとめて2文字 [左, 右] で返す
//        h s u : リング(色の価値の総和 2 1 0)
//        o p y : 文字(Ω Φ Ψ)
//        n     : 何もない
//        -     : そのカメラを使っていない
//
// 使い方
//   RaspiCamera cam;
//   setup(): cam.begin(Serial2, RX_PIN, TX_PIN);
//   loop() : cam.update();            // 毎回呼ぶ。返事を待たずにすぐ戻る
//            char l = cam.left();     // 'h' 's' 'u' 'o' 'p' 'y' 'n'、結果がなければ 0
//            char r = cam.right();
//
// ラズパイ側のプログラム: main/main.py (返す文字を変えたら両方直すこと)
#pragma once
#include <Arduino.h>

class RaspiCamera {
 public:
  static constexpr char     REQUEST          = 'A';  // ラズパイへの合図
  static constexpr uint32_t BAUD             = 115200;
  static constexpr uint32_t POLL_INTERVAL_MS = 50;   // 合図を送る間隔
  static constexpr uint32_t REPLY_TIMEOUT_MS = 20;   // 合図を送ってから2文字そろうまで待つ最大時間
  static constexpr uint8_t  MAX_MISS         = 10;   // 返事のない状態がこの回数続いたら、左右の結果を 0 にする

  void begin(HardwareSerial& ser, int8_t rxPin, int8_t txPin, uint32_t baud = BAUD);

  // loop() の中で毎回呼ぶ。合図の送信と返事の受信を進める(待たずにすぐ戻る)
  // 左右どちらかの結果、またはつながっているかどうかが変わったときに true を返す
  bool update();

  char left() const { return left_; }    // 左カメラの結果。結果がなければ 0
  char right() const { return right_; }  // 右カメラの結果。結果がなければ 0
  bool connected() const { return miss_ < MAX_MISS; }  // ラズパイから返事が来ているか

 private:
  HardwareSerial* ser_ = nullptr;
  bool     waiting_ = false;  // 合図を送って返事を待っているところか
  uint32_t sentAt_  = 0;      // 合図を送った時刻
  char     buf_[2];
  uint8_t  n_     = 0;        // 受け取った文字数
  uint8_t  miss_  = MAX_MISS; // 返事のない回数(最初は未接続扱い)
  char     left_  = 0;
  char     right_ = 0;
};
