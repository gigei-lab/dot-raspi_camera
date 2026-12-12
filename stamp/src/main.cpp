// ラズパイ(カメラ2台)との通信の動作確認用プログラム(M5StampS3 / M5StampS3A)
// メインマイコンのプログラムには raspi_camera.h / raspi_camera.cpp を組み込み、
// このファイルの setup() / loop() と同じように呼び出す。
//
// 結果が変わるたびにシリアルモニタ(USB)に表示し、本体LEDの色でも示す。
// ラズパイ側のプログラム: main/main.py
#include <Arduino.h>
#include <FastLED.h>
#include "raspi_camera.h"

// デバッグ表示用のシリアル(PCのシリアルモニタ)。
// このボード設定では Serial が UART0(ピン43/44)になるため、USB 側を使う
#if ARDUINO_USB_CDC_ON_BOOT
#define DebugSerial Serial
#else
#define DebugSerial USBSerial
#endif

// ================= 設定 =================
// ラズパイと接続(TX と RX は交差: G43 → ラズパイ ピン10(GPIO15 RX)、G44 ← ラズパイ ピン8(GPIO14 TX)、GND どうしもつなぐ)
// 基板ではこのピンを使う(2026-12 に基板で通信できることを確認。G9/G10・G9/G7 では基板の配線につながらなかった)。
// ESP32-S3 はどのピンでも UART にできる
#define PI_RX_PIN  44
#define PI_TX_PIN  43
// 配線の確認モード(1 にすると UART を使わない)。
//   TX のピンを 0.5秒ごとに HIGH/LOW に切り替え(ラズパイのピン10 で読める)、
//   RX のピンの状態を LED に出す(HIGH = 緑、LOW = 赤。ラズパイのピン8 を切り替えると色が変わる)。
//   ふだんは 0 にしておく
#define PIN_TEST   0
#define LED_PIN    21    // 本体フルカラーLED(G21)
// StampS3A は LED の電源を G38(LED_EN)で入れる(HIGH で点く)。StampS3 は電源が入るとすぐ点くので要らないが、あっても困らない
#define LED_EN_PIN 38
#define NUM_LEDS   1
const uint8_t LED_BRIGHTNESS = 32;  

RaspiCamera cam;
CRGB leds[NUM_LEDS];

// 結果に応じてLEDの色を変える　H,S,Uがcognitiveの結果, o,p,yはΩ, Φ, Ψである nはnothingである
//もじは二文字連続で送られてくるが、一文字目が左、二文字目が右である

void read_camera(char l, char r) {
  char v = (r && r != 'n') ? r : l;
  CRGB color;
  if (v == 'h') {
    color = CRGB::Red;
  } else if (v == 's') {
    color = CRGB::Yellow;
  } else if (v == 'u') {
    color = CRGB::Green;
  } else if (v == 'o') {
    color = CRGB::Blue;
  } else if (v == 'p') {
    color = CRGB::Cyan;     // 水色
  } else if (v == 'y') {
    color = CRGB::Magenta;  // 紫
  } else {
    color = CRGB::Black;    // 消灯
  }
  leds[0] = color;
  FastLED.show();
}

// 本体LEDの準備(StampS3A では先に LED の電源を入れる)
void led_begin() {
  pinMode(LED_EN_PIN, OUTPUT);
  digitalWrite(LED_EN_PIN, HIGH);
  FastLED.addLeds<WS2812B, LED_PIN, GRB>(leds, NUM_LEDS);
  FastLED.setBrightness(LED_BRIGHTNESS);
}

#if PIN_TEST
void setup() {
  DebugSerial.begin(115200);
  pinMode(PI_TX_PIN, OUTPUT);
  pinMode(PI_RX_PIN, INPUT_PULLDOWN);  // 何もつながっていなければ LOW(赤)
  led_begin();
}

void loop() {
  static bool tx = false;
  static uint32_t last = 0;
  if (millis() - last >= 500) {
    last = millis();
    tx = !tx;
    digitalWrite(PI_TX_PIN, tx);
    bool rx = digitalRead(PI_RX_PIN);
    leds[0] = rx ? CRGB::Green : CRGB::Red;
    FastLED.show();
    DebugSerial.printf("配線の確認: G%d(TX) を %s にした  G%d(RX) は %s\n",
                       PI_TX_PIN, tx ? "HIGH" : "LOW ", PI_RX_PIN, rx ? "HIGH" : "LOW");
  }
}
#else
void setup() {
  DebugSerial.begin(115200);
  cam.begin(Serial2, PI_RX_PIN, PI_TX_PIN);

  led_begin();
  leds[0] = CRGB::Yellow;  // 起動の合図
  FastLED.show();
  // リセット直後の表示がシリアルモニタにつながる前に流れてしまわないよう、少し待つ
  uint32_t t0 = millis();
  while (!DebugSerial && millis() - t0 < 2000) delay(10);
  DebugSerial.printf("start  ラズパイとの通信: TX=G%d → ラズパイ ピン10、RX=G%d ← ラズパイ ピン8\n",
                     PI_TX_PIN, PI_RX_PIN);
}

void loop() {
  if (cam.update()) {  // 結果が変わったときだけ
    char l = cam.left(), r = cam.right(); //lとrにデータが格納されている
    DebugSerial.printf("L:%c R:%c%s\n", l ? l : '-', r ? r : '-',
                       cam.connected() ? "" : "  (ラズパイから返事なし)");
    read_camera(l, r);
  }
  // 動いていることが分かるよう、返事がない間は3秒ごとに表示する
  static uint32_t lastAlive = 0;
  if (!cam.connected() && millis() - lastAlive >= 3000) {
    lastAlive = millis();
    DebugSerial.printf("合図 'A' を送っています(TX=G%d)。ラズパイから返事なし\n", PI_TX_PIN);
  }
  // ここにメインマイコンの他の処理を書いても、通信は止まらない
}
#endif
