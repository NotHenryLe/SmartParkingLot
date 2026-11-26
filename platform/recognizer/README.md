# Recognizer

The vehicle and plate recognition service of the Smart Parking Lot platform. It takes one image
and returns what it measured: vehicles, plates, plate text, colour, body type, view, quality
numbers and an appearance embedding. It does not judge. The backend decides what the numbers
mean (spec section 5.2).

## Models

The service needs the six model files listed in `models/manifest.json` (`vehicle_detector`,
`plate_detector`, `char_detector`, `image_encoder`, `body_type_head`, `zero_shot_text`). They are
git-ignored and never baked into the image. They are rebuilt by `ml/` (step 7 of `ml/README.md`),
which also writes the manifest. At start-up the service checks every file against its hash and
exits, naming the problem, if one is missing or altered.

## API

- `POST /v1/analyze`: multipart field `image` (JPEG, PNG or WebP). Returns an `AnalyzeResult`.
  `413` above 25 MB, `422` when the bytes are not a readable image. One image is analysed at a
  time.
- `GET /health`: `{"status": "ok", "models": {role: version}}`.

Run it with:

```
MODELS_DIR=recognizer/models uvicorn spl_recognizer.service:create_app --factory --port 8000
```

In compose it is the `recognizer` service: `./recognizer/models` is mounted at `/models`, no port
is published, and the backend reaches it at `RECOGNIZER_URL`.

## Tests

```
pip install ./shared/sp_schemas "./recognizer[dev,onnx,service]"
pytest tests -q
```

Without the model files, the tests marked `models` skip and the rest run (the service tests use a
stub analyser). With them, point `MODELS_DIR` at the folder that holds the files:

```
MODELS_DIR=/path/to/models pytest tests -q
```
