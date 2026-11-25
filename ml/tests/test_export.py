"""The export's pure parts: the input recipes the manifest records reproduce the libraries the
models were made with; the encoder-file rule, the licences and the manifest's six roles. No model
files are needed."""

import typing

import numpy as np
import pytest
from PIL import Image

from spl_ml.datasets.body_type import STANFORD, VTID2
from spl_ml.eval.latency import choose_encoder, opt_out_of_power_throttling
from spl_ml.export.export_all import (
    LICENCES,
    encoder_input,
    letterbox_input,
    write_manifest,
)
from spl_ml.export.parity import evenly_spaced
from spl_ml.export.recipes import encoder_pixels, letterbox, nms_detections, plate_detections
from spl_ml.paths import use_d_drive_caches
from spl_recognizer.manifest import ModelEntry, ModelRole, load_manifest

SHAPES = [(37, 91), (600, 200), (320, 320), (1080, 1920), (3000, 4000)]

#: The checkpoint's preprocessor_config.json (google/siglip2-base-patch16-224 at 75de2d5).
SIGLIP2_PROCESSOR = {
    "do_convert_rgb": None,
    "do_normalize": True,
    "do_rescale": True,
    "do_resize": True,
    "image_mean": [0.5, 0.5, 0.5],
    "image_std": [0.5, 0.5, 0.5],
    "resample": 2,
    "rescale_factor": 0.00392156862745098,
    "size": {"height": 224, "width": 224},
}


def noise(shape: tuple[int, int], seed: int = 0) -> np.ndarray:
    return np.random.default_rng(seed).integers(0, 256, (*shape, 3), dtype=np.uint8)


@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("size", [320, 640])
def test_letterbox_is_what_ultralytics_feeds_an_onnx_model(shape, size):
    use_d_drive_caches()
    from ultralytics.data.augment import LetterBox

    bgr = noise(shape)
    ours = letterbox(bgr, letterbox_input("images", size))
    padded = LetterBox((size, size), auto=False)(image=bgr)  # Ultralytics' predictor, ONNX
    theirs = np.ascontiguousarray(padded[..., ::-1].transpose(2, 0, 1))[None].astype(np.float32)
    np.testing.assert_array_equal(ours.tensor, theirs / 255)
    assert ours.tensor.shape == (1, 3, size, size) and ours.tensor.dtype == np.float32


@pytest.mark.parametrize("shape", SHAPES)
def test_letterbox_is_open_image_models_preprocess(shape):
    from open_image_models.detection.core.yolo_v9.preprocess import preprocess

    bgr = noise(shape)
    ours = letterbox(bgr, letterbox_input("images", 640))
    theirs, ratio, (dw, dh) = preprocess(bgr, 640)
    np.testing.assert_array_equal(ours.tensor, theirs)
    assert (ours.ratio, ours.dw, ours.dh) == (ratio[0], dw, dh)


def test_nms_rows_drop_the_zero_padding_and_map_back_as_ultralytics_does():
    use_d_drive_caches()
    import torch
    from ultralytics.utils.ops import scale_boxes

    bgr = noise((100, 400))  # r 0.8: 320 x 80, padded 120 above and below
    box = letterbox(bgr, letterbox_input("images", 320))
    output = np.zeros((1, 300, 6), np.float32)
    output[0, 0] = [40, 130, 80, 170, 0.9, 3]
    output[0, 1] = [-8, 110, 330, 210, 0.5, 1]  # spills past the frame: clipped
    found = nms_detections(output, box, bgr.shape)
    assert found.shape == (2, 6)
    expected = scale_boxes((320, 320), torch.from_numpy(output[0, :2, :4].copy()), bgr.shape)
    np.testing.assert_allclose(found[:, :4], expected.numpy(), atol=1e-4)
    np.testing.assert_allclose(found[:, 4:], [[0.9, 3], [0.5, 1]], atol=1e-6)
    assert nms_detections(np.zeros((1, 300, 6), np.float32), box, bgr.shape).shape == (0, 6)


def test_plate_rows_keep_the_packages_threshold_and_mapping():
    from open_image_models.detection.core.yolo_v9.postprocess import convert_to_detection_result

    bgr = noise((480, 1000))
    box = letterbox(bgr, letterbox_input("images", 640))
    output = np.array(
        [
            [0, 100, 300, 200, 340, 0, 0.8],
            [0, 10, 10, 20, 20, 0, 0.1],  # under the threshold
            [0, 5, 170, 60, 470, 0, 0.25],  # at it: kept
        ],
        np.float32,
    )
    ours = plate_detections(output, box, score_min=0.25)
    theirs = convert_to_detection_result(
        output.copy(), {0: "License Plate"}, (box.ratio, box.ratio), (box.dw, box.dh), 0.25
    )
    assert [tuple(int(v) for v in row[:4]) for row in ours] == [
        (r.bounding_box.x1, r.bounding_box.y1, r.bounding_box.x2, r.bounding_box.y2) for r in theirs
    ]
    np.testing.assert_allclose(ours[:, 4], [r.confidence for r in theirs])


@pytest.mark.parametrize("shape", [(37, 91), (600, 200), (224, 224), (3000, 4000)])
def test_encoder_pixels_are_the_siglip_pil_processors(shape):
    from transformers.models.siglip.image_processing_pil_siglip import SiglipImageProcessorPil

    processor = SiglipImageProcessorPil(**SIGLIP2_PROCESSOR)
    spec = encoder_input(processor.to_dict())
    image = Image.fromarray(noise(shape, seed=1))
    theirs = processor(images=image, return_tensors="np")["pixel_values"][0]
    ours = encoder_pixels(image, spec)
    assert ours.dtype == np.float32 and ours.shape == (3, 224, 224)
    np.testing.assert_array_equal(ours, theirs)


def test_encoder_input_refuses_a_processor_it_does_not_describe():
    with pytest.raises(ValueError, match="resample"):
        encoder_input({**SIGLIP2_PROCESSOR, "resample": 3})


def test_the_encoder_ships_int8_only_when_fp32_is_slow_and_int8_is_close():
    assert choose_encoder(fp32_p95_s=0.15, int8_min_cosine=0.995)[0] == "fp32"  # 0.75 s
    assert choose_encoder(fp32_p95_s=0.2, int8_min_cosine=0.995)[0] == "fp32"  # 1.0 s: not over
    assert choose_encoder(fp32_p95_s=0.25, int8_min_cosine=0.995)[0] == "int8"  # 1.25 s
    assert choose_encoder(fp32_p95_s=0.25, int8_min_cosine=0.98)[0] == "fp32"  # int8 too far off


def test_the_latency_process_opts_out_of_windows_power_throttling():
    # Throttled, a windowless process ran every session about ten times slower (THROTTLING_NOTE).
    assert opt_out_of_power_throttling().startswith(("opted out", "not on Windows"))


def test_the_licences_are_the_plans_and_the_rulings():
    assert LICENCES["vehicle_detector"] == "AGPL-3.0 (Ultralytics)"
    assert LICENCES["plate_detector"] == "MIT (open-image-models)"
    assert LICENCES["image_encoder"] == "Apache-2.0"
    assert LICENCES["zero_shot_text"] == "Apache-2.0"
    assert LICENCES["char_detector"] == (
        "AGPL-3.0 (trained with Ultralytics); data: winter2897 (no licence stated),"
        " synthetic (Barlow Condensed, OFL 1.1)"
    )
    head = LICENCES["body_type_head"]
    assert VTID2.licence in head and STANFORD.licence in head and "tanganke/stanford_cars" in head
    assert "Kaggle" not in head and "CC0" not in head  # the Kaggle set was not used
    assert set(LICENCES) == set(typing.get_args(ModelRole))


def entry(role: str) -> ModelEntry:
    return ModelEntry(
        file=f"{role}.bin", version="v", sha256="0" * 64, source="s", licence="l",
        input={}, output="o",
    )  # fmt: skip


def test_the_manifest_is_written_only_with_all_six_roles(tmp_path):
    roles = typing.get_args(ModelRole)
    path = tmp_path / "manifest.json"
    write_manifest({role: entry(role) for role in roles}, path)
    assert list(load_manifest(path).models) == list(roles)
    with pytest.raises(ValueError, match="zero_shot_text"):
        write_manifest({role: entry(role) for role in roles[:-1]}, path)


def test_evenly_spaced_picks_n_rows_across_the_list():
    assert evenly_spaced(list(range(10)), 4) == [0, 2, 5, 7]
    assert evenly_spaced(list(range(3)), 5) == [0, 1, 2]
