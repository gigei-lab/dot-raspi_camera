import cv2

camera = cv2.VideoCapture(0)

print("isOpened:", camera.isOpened())

success, frame = camera.read()

print("success:", success)
print("frame:", frame)

camera.release()