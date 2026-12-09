#this is valid program
import serial
import time
import concurrent.futures
from gpiozero import LED          # ★追加

ser = serial.Serial('/dev/ttyAMA0', 115200, timeout = 1.0)
led = LED(17)                     # ★追加: GPIO17(物理11番)にLEDを接続

def func1():
    while True:
        data = ser.read(ser.in_waiting or 1)
        if data:
            print(data.decode('utf-8', errors='replace'), end='', flush=True)
            led.blink(on_time=0.1, off_time=0.1, n=3, background=True)

def func2():
    while True:
        flag=bytes(input(),'utf-8')

        #シリアル通信で文字を送信する際は, byte文字列に変換する
        #input()する際の文字列はutf-8

        ser.write(flag)

        #シリアル通信:送信

        if(flag==bytes('z','utf-8')):
            break;

        time.sleep(0.001)

    ser.close()
    led.close()                   # ★追加: 終了時にLEDを解放

if __name__ == "__main__":
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=2)
    executor.submit(func1)
    executor.submit(func2)