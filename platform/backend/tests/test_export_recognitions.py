"""The training-data export of labelled recognitions - plan 4c, Task 10. The pure
helpers here; the folders it writes are checked against PostgreSQL in
test_db_recognition_retention.py."""

from PIL import Image
from sp_schemas.plate import CHAR_CLASSES
from sp_schemas.recognition import CharBoxOut

from scripts.export_recognitions import crop, yolo_lines


def test_yolo_lines():
    chars = [CharBoxOut(char="K", conf=0.9, box=(10.0, 5.0, 30.0, 45.0))]
    index = CHAR_CLASSES.index("K")
    assert yolo_lines(chars, 100, 50) == [f"{index} 0.200000 0.500000 0.200000 0.800000"]


def test_yolo_lines_skip_a_character_outside_the_classes():
    chars = [CharBoxOut(char="?", conf=0.9, box=(0.0, 0.0, 10.0, 10.0))]
    assert yolo_lines(chars, 100, 50) == []


def test_crop_rounds_like_the_pipeline_and_clips():
    image = Image.new("RGB", (100, 80))
    # The pipeline floors x1/y1 and rounds x2/y2, so a stored (integer) box crops identically.
    assert crop(image, (9.6, 4.2, 20.4, 30.4)).size == (11, 26)
    assert crop(image, (-5.0, -5.0, 120.0, 90.0)).size == (100, 80)
    assert crop(image, (10.0, 10.0, 50.0, 40.0)).size == (40, 30)
