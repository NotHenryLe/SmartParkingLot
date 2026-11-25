"""The export's pure parts: the input recipes the manifest records (spl_recognizer.preprocess)
reproduce the libraries the models were made with; the encoder-file rule, the licences, the
sources, the graphs' NMS constants, the files' metadata and the manifest's six roles. Only the test
marked `models` needs the exported files."""

import typing
from importlib import metadata

import numpy as np
import pytest
from PIL import Image

from spl_ml.datasets import synthetic_plates, winter2897
from spl_ml.datasets.body_type import STANFORD, VTID2
from spl_ml.eval.latency import choose_encoder, human_size, opt_out_of_power_throttling
from spl_ml.export.export_all import (
    LICENCES,
    YOLO11N_URL,
    char_detector_source,
    drive_letter_paths,
    encoder_input,
    export_call,
    letterbox_input,
    nms_constants,
    scrub_metadata,
    write_manifest,
)
from spl_ml.export.parity import evenly_spaced
from spl_ml.paths import MODELS_OUT, REPO, use_d_drive_caches
from spl_recognizer.manifest import ModelEntry, ModelRole, load_manifest
from spl_recognizer.preprocess import encoder_pixels, letterbox, nms_detections, plate_detections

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


def test_the_character_detector_source_names_every_source_url():
    weights = "ml/runs/ocr-chars-20261201/weights/best.pt"
    source = char_detector_source(weights, "a" * 64, "b" * 64, "export(...)", "ml/reports/r.md")
    assert YOLO11N_URL == "https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo11n.pt"
    for url in (YOLO11N_URL, winter2897.SOURCE_URL, synthetic_plates.FONT_URL):
        assert url in source
    assert "a" * 64 in source and "b" * 64 in source  # best.pt's and yolo11n.pt's SHA-256
    assert f"{weights} (SHA-256 {'a' * 64})" in source and "evaluated in ml/reports/r.md" in source


def test_the_export_call_says_when_onnxslim_did_not_slim_the_graph():
    nms = {"conf": 0.25, "iou": 0.5, "max_det": 300}
    assert "simplify=True" in export_call(320, nms, slimmed=False)
    assert "onnxslim absent: not slimmed" in export_call(320, nms, slimmed=False)
    assert "not slimmed" not in export_call(320, nms, slimmed=True)


def test_the_encoder_recipe_names_the_pillow_it_depends_on():
    made_with = encoder_input(SIGLIP2_PROCESSOR)["made_with"]
    assert f"Pillow {metadata.version('pillow')}" in made_with
    assert f"transformers {metadata.version('transformers')}" in made_with


def tiny_nms_model(path, constants: bool, properties: dict[str, str] | None = None) -> None:
    """A one-node ONNX file: NonMaxSuppression, its three thresholds given as Constant nodes (as
    the exporters write them) or as initializers, with the metadata `properties`."""
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    values = {
        "max_boxes": np.array([100], np.int64),
        "iou": np.array(0.45, np.float32),
        "score": np.array([0.001], np.float32),
    }
    tensors = [numpy_helper.from_array(value, name) for name, value in values.items()]
    nodes = [helper.make_node("Constant", [], [t.name], value=t) for t in tensors if constants]
    nodes.append(helper.make_node("NonMaxSuppression", ["boxes", "scores", *values], ["selected"]))
    graph = helper.make_graph(
        nodes,
        "nms",
        [
            helper.make_tensor_value_info("boxes", TensorProto.FLOAT, [1, 4, 4]),
            helper.make_tensor_value_info("scores", TensorProto.FLOAT, [1, 1, 4]),
        ],
        [helper.make_tensor_value_info("selected", TensorProto.INT64, [None, 3])],
        initializer=[] if constants else tensors,
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)])
    for key, value in (properties or {}).items():
        model.metadata_props.add(key=key, value=value)
    onnx.save(model, str(path))


@pytest.mark.parametrize("constants", [True, False])
def test_nms_constants_are_read_from_the_graph(tmp_path, constants):
    path = tmp_path / "nms.onnx"
    tiny_nms_model(path, constants)
    found = nms_constants(path)
    assert found["max_output_boxes_per_class"] == 100
    assert found["iou_threshold"] == pytest.approx(0.45)
    assert found["score_threshold"] == pytest.approx(0.001)


def test_metadata_paths_in_the_repository_become_relative_and_others_are_refused(tmp_path):
    import onnx

    path = tmp_path / "model.onnx"
    data = REPO / "ml" / "data" / "ocr" / "data.yaml"
    docs = "https://docs.ultralytics.com"
    tiny_nms_model(path, True, {"description": f"model trained on {data}", "docs": docs})
    assert drive_letter_paths(path) != {} or not REPO.drive  # a drive-letter path, on Windows
    assert scrub_metadata(path) == ["description"]
    properties = {p.key: p.value for p in onnx.load(str(path)).metadata_props}
    assert properties == {"description": "model trained on ml/data/ocr/data.yaml", "docs": docs}
    assert drive_letter_paths(path) == {}
    assert scrub_metadata(path) == []  # nothing left to change

    other = tmp_path / "other.onnx"
    tiny_nms_model(other, True, {"description": r"trained on C:\Users\someone\data.yaml"})
    with pytest.raises(ValueError, match="description"):
        scrub_metadata(other)


@pytest.mark.models
def test_no_exported_file_carries_a_drive_letter_path():
    manifest_path = MODELS_OUT / "manifest.json"
    if not manifest_path.is_file():
        pytest.skip("no manifest.json: run python -m spl_ml.export.export_all")
    files = [
        MODELS_OUT / model.file
        for model in load_manifest(manifest_path).models.values()
        if model.file.endswith(".onnx")
    ]
    if not all(path.is_file() for path in files):
        pytest.skip("the exported files are absent")
    assert {path.name: drive_letter_paths(path) for path in files} == {p.name: {} for p in files}


def test_file_sizes_under_a_megabyte_are_shown_in_kilobytes():
    assert human_size(17458) == "17.5 KB"
    assert human_size(38041921) == "38.0 MB"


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


def test_the_names_the_committed_reports_use_still_resolve_to_the_moved_code():
    # The export report names spl_ml.export.recipes; the body-type trainer exported the heads.
    from spl_ml.export import recipes
    from spl_ml.train import body_type
    from spl_recognizer import heads, preprocess

    for name in recipes.__all__:
        assert getattr(recipes, name) is getattr(preprocess, name)
    assert set(recipes.__all__) == {
        "Letterboxed", "letterbox", "nms_detections", "plate_detections", "encoder_pixels"
    }
    assert body_type.head_probabilities is heads.head_probabilities
    assert body_type.zero_shot_logits is heads.zero_shot_logits
