from ultralytics import YOLO
from ultralytics.engine.results import Results

model = YOLO('yolov8n.pt')
results: list[Results] = model(
    'https://ultralytics.com/images/bus.jpg',
    save=True
)