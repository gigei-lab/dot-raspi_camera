"""
メインマイコンとの UART 通信
(functions/communication/uart_M5stamps3_test/test.py をもとにしたもの)

メインマイコンとは UART 1本でつなぐ。メインマイコンが合図('A')を送ってくるたびに、
左右のカメラの最新の認識結果をまとめて2文字 [左, 右] で返す。
"""
import threading

import serial

BAUD = 115200


class UartResponder:
    """1つのシリアルポートで、合図(request)が来たら get_reply() の文字列を返す"""

    def __init__(self, port: str, request: str, get_reply, baud=BAUD):
        self.port = port
        self.request = request.encode("utf-8")
        self.get_reply = get_reply
        self.ser = serial.Serial(port, baud, timeout=1.0)
        self._running = True
        self._rx = threading.Thread(target=self._loop, daemon=True)
        self._rx.start()

    def _loop(self):
        while self._running:
            try:
                data = self.ser.read(self.ser.in_waiting or 1)
            except (serial.SerialException, TypeError):
                break  # close() された
            # 合図が溜まっていても、返すのは1回だけ(最新の結果を返せば十分)
            if self.request in data:
                # シリアル通信で文字を送信する際は、バイト列に変換する
                self.ser.write(self.get_reply().encode("utf-8"))

    def close(self):
        self._running = False
        self.ser.close()
        self._rx.join(timeout=2.0)
