import os
import time

from picamera2 import Picamera2

picam2 = Picamera2()
picam2.configure(picam2.create_still_configuration(main={"size": (640, 640)}))
picam2.start()
time.sleep(2)   # 露出が安定するまで待つ

try:
    while True:
        # 一度別名で保存してから置き換える(書き込み途中の画像を見ないため)
        picam2.capture_file("tmp.jpg")
        os.replace("tmp.jpg", "latest.jpg")
        time.sleep(0.025)   # 更新間隔(秒)
except KeyboardInterrupt:
    pass
finally:
    picam2.stop()