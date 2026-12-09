"""
M5StampS3 との UART 通信
(communication/uart_M5stamps3_test/test.py をもとにしたもの)

Stamp 側は受信した1文字をそのまま送り返す(エコー)。
受信した文字は表示し、GPIO17 の LED を点滅させる。
"""
import threading

import serial
from gpiozero import LED

PORT = "/dev/ttyAMA0"
BAUD = 115200
LED_PIN = 17  # GPIO17(物理11番)


class Uart:
    def __init__(self, port=PORT, baud=BAUD):
        self.ser = serial.Serial(port, baud, timeout=1.0)
        self.led = LED(LED_PIN)
        self._running = True
        self._lock = threading.Lock()
        self._rx = threading.Thread(target=self._receive_loop, daemon=True)
        self._rx.start()

    def send(self, ch: str):
        """英小文字1文字を送信する(シリアル通信ではバイト列に変換して送る)"""
        with self._lock:
            self.ser.write(ch.encode("utf-8"))

    def _receive_loop(self):
        while self._running:
            try:
                data = self.ser.read(self.ser.in_waiting or 1)
            except (serial.SerialException, TypeError):
                break  # close() された
            if data:
                print("[UART受信]", data.decode("utf-8", errors="replace"), flush=True)
                self.led.blink(on_time=0.1, off_time=0.1, n=3, background=True)

    def close(self):
        self._running = False
        self.ser.close()
        self._rx.join(timeout=2.0)
        self.led.close()
