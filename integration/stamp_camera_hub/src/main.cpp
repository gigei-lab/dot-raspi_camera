// M5StampS3: 左右のカメラ(ラズパイ)から認識結果を集め、I2C でメインマイコンに渡す
// (旧ロボットの Stamp プログラム(Maix カメラ2台)をもとにしたもの)
//
// 通信の流れ
//   1. Stamp → ラズパイ : 合図を1文字送る。右カメラ用ポートに 'R'、左カメラ用ポートに 'L'
//   2. ラズパイ → Stamp : そのカメラの最新の結果を英小文字1文字で返す
//        h s u : リング(色の価値の総和 2 1 0)
//        o p y : 文字(Ω Φ Ψ)
//        n     : 何もない
//   3. メインマイコン → Stamp : I2C(アドレス 0x58)で読み出すと [左の結果, 右の結果] の2バイトを返す
//        旧プログラムと同じく、左は大文字・右は小文字にして渡す。
//        返事がないカメラ(未接続・ラズパイ停止中)は 0
//
// ラズパイ側のプログラム: integration/main.py
#include <Arduino.h>
#include <Wire.h>
#include <FastLED.h>

// デバッグ表示用のシリアル(PCのシリアルモニタ)。
// このボード設定では Serial が UART0(ピン43/44 = 右カメラと同じ)になるため、USB 側を使う
#if ARDUINO_USB_CDC_ON_BOOT
#define DebugSerial Serial
#else
#define DebugSerial USBSerial
#endif

// ================= 設定 =================
#define SDA_PIN       13    // I2C(メインマイコンと接続)
#define SCL_PIN       15
#define I2C_DEV_ADDR  0x58
#define LED_PIN       21    // 本体フルカラーLED(G21)
#define NUM_LEDS      1     // 本体フルカラーLEDの数

#define R_RX_PIN      44    // 右カメラ: Serial2 (受信テスト用プログラムで動作確認済みの配線)
#define R_TX_PIN      43
#define L_RX_PIN      5     // 左カメラ: Serial1 (旧プログラムと同じ)
#define L_TX_PIN      3
#define ENABLE_L      0     // 1: 左カメラも使う(左カメラをつないだら 1 にする)

const uint32_t BAUD             = 115200;
const uint32_t POLL_INTERVAL_MS = 50;  // 1台に合図を送ったあとの待ち時間
const uint32_t REPLY_TIMEOUT_MS = 20;  // 合図を送ってから返事を待つ最大時間
const uint8_t  MAX_MISS         = 10;  // 返事のない状態がこの回数続いたら、そのカメラの結果を 0 にする
const uint8_t  LED_BRIGHTNESS   = 32;

// ================= 変数 =================
// カメラ1台分の状態
struct Camera {
  const char*      name;
  HardwareSerial&  ser;
  char             request;  // 合図の文字
  bool             upper;    // I2C で渡すときに大文字にするか
  volatile uint8_t value;    // I2C で渡す値(0 = 返事なし)
  uint8_t          miss;     // 返事のない回数
};

Camera camR = {"R", Serial2, 'R', false, 0, 0};
Camera camL = {"L", Serial1, 'L', true,  0, 0};

CRGB leds[NUM_LEDS];

// ================= 関数 =================
bool isValidReply(int ch) {
  return ch > 0 && strchr("hsuopyn", ch) != nullptr;
}

// 合図を送り、返事を受け取って value を更新する
void poll(Camera& c) {
  while (c.ser.available()) c.ser.read();  // 遅れて届いた古い返事は捨てる
  c.ser.write(c.request);

  int got = -1;
  uint32_t t0 = millis();
  while (millis() - t0 < REPLY_TIMEOUT_MS) {
    if (c.ser.available()) {
      got = c.ser.read();
      break;
    }
    delay(1);
  }

  uint8_t before = c.value;
  if (isValidReply(got)) {
    c.miss  = 0;
    c.value = c.upper ? toupper(got) : got;
  } else if (c.miss < MAX_MISS && ++c.miss >= MAX_MISS) {
    c.value = 0;
  }

  if (c.value != before) {  // 変わったときだけ表示する
    DebugSerial.printf("[%s] %c\n", c.name, c.value ? (char)c.value : '-');
  }
}

// 結果に応じてLEDの色を変える(右を優先。何もなければ消灯)
void showLed() {
  uint8_t v = (camR.value && tolower(camR.value) != 'n') ? camR.value : camL.value;
  CRGB color;
  switch (tolower(v)) {
    case 'h': color = CRGB::Red;     break;
    case 's': color = CRGB::Yellow;  break;
    case 'u': color = CRGB::Green;   break;
    case 'o': color = CRGB::Blue;    break;
    case 'p': color = CRGB::Cyan;    break;  // 水色
    case 'y': color = CRGB::Magenta; break;  // 紫
    default:  color = CRGB::Black;   break;  // 消灯
  }
  if (leds[0] != color) {  // 色が変わったときだけ更新する
    leds[0] = color;
    FastLED.show();
  }
}

// メインマイコンから読み出されたとき: [左, 右] の2バイトを返す
void onRequest() {
  Wire.write(camL.value);
  Wire.write(camR.value);
}

// ================= setup / loop =================
void setup() {
  DebugSerial.begin(115200);

  Wire.setPins(SDA_PIN, SCL_PIN);
  Wire.onRequest(onRequest);
  Wire.begin((uint8_t)I2C_DEV_ADDR);

  Serial2.begin(BAUD, SERIAL_8N1, R_RX_PIN, R_TX_PIN);
#if ENABLE_L
  Serial1.begin(BAUD, SERIAL_8N1, L_RX_PIN, L_TX_PIN);
#endif

  FastLED.addLeds<WS2812B, LED_PIN, GRB>(leds, NUM_LEDS);
  FastLED.setBrightness(LED_BRIGHTNESS);
  leds[0] = CRGB::Yellow;  // 起動の合図
  FastLED.show();
  delay(50);
  DebugSerial.println("start");
}

void loop() {
#if ENABLE_L
  poll(camL);
  showLed();
  delay(POLL_INTERVAL_MS);
#endif
  poll(camR);
  showLed();
  delay(POLL_INTERVAL_MS);
}
