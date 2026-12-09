// ラズパイ(カメラ2台)との通信の動作確認用プログラム(M5StampS3)
// メインマイコンのプログラムには raspi_camera.h / raspi_camera.cpp を組み込み、
// このファイルの setup() / loop() と同じように呼び出す。
//
// 結果が変わるたびにシリアルモニタ(USB)に表示し、本体LEDの色でも示す。
// ラズパイ側のプログラム: main/main.py
#include <Arduino.h>
#include <FastLED.h>
#include "raspi_camera.h"

// デバッグ表示用のシリアル(PCのシリアルモニタ)。
// このボード設定では Serial が UART0(ピン43/44 = ラズパイと同じ)になるため、USB 側を使う
#if ARDUINO_USB_CDC_ON_BOOT
#define DebugSerial Serial
#else
#define DebugSerial USBSerial
#endif

// ================= 設定 =================
#define PI_RX_PIN  44    // ラズパイと接続(受信テスト用プログラムで動作確認済みの配線)
#define PI_TX_PIN  43
#define LED_PIN    21    // 本体フルカラーLED(G21)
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

void setup() {
  DebugSerial.begin(115200);
  cam.begin(Serial2, PI_RX_PIN, PI_TX_PIN);

  FastLED.addLeds<WS2812B, LED_PIN, GRB>(leds, NUM_LEDS);
  FastLED.setBrightness(LED_BRIGHTNESS);
  leds[0] = CRGB::Yellow;  // 起動の合図
  FastLED.show();
  delay(50);
  DebugSerial.println("start");
}

void loop() {
  if (cam.update()) {  // 結果が変わったときだけ
    char l = cam.left(), r = cam.right(); //lとrにデータが格納されている
    DebugSerial.printf("L:%c R:%c%s\n", l ? l : '-', r ? r : '-',
                       cam.connected() ? "" : "  (ラズパイから返事なし)");
    read_camera(l, r);
  }
  // ここにメインマイコンの他の処理を書いても、通信は止まらない
}
