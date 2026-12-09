import os
import time

import cv2
from picamera2 import Picamera2
from ultralytics import YOLO

model = YOLO("yolov8n.pt")

picam2 = Picamera2()
picam2.configure(
    picam2.create_preview_configuration(main={"format": "RGB888", "size": (640, 480)})
)
picam2.start()

try:
    while True:
        frame = picam2.capture_array()
        results = model(frame, imgsz=320, conf=0.5, verbose=False)

        # 位置とクラス名を表示
        for box in results[0].boxes:
            name = model.names[int(box.cls)]
            x1, y1, x2, y2 = box.xyxy[0].tolist()
            print(f"{name} {float(box.conf):.2f} ({x1:.0f},{y1:.0f})-({x2:.0f},{y2:.0f})")

        # 枠付き画像を保存(書き込み途中の画像を見ないよう、一度別名で保存して置き換える)
        cv2.imwrite("tmp.jpg", results[0].plot())
        os.replace("tmp.jpg", "result.jpg")

        time.sleep(0.2)   # 負荷を下げる
except KeyboardInterrupt:
    pass
finally:
    picam2.stop()