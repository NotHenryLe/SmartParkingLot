# Recognizer models

This folder holds the model files the recognizer service loads at start-up. Only this
README and `manifest.json` are committed. The `.onnx` files and anything else placed here
are ignored by git, because they are large and are rebuilt from source.

- `manifest.json` lists each model by role (`vehicle_detector`, `plate_detector`,
  `char_detector`, `image_encoder`, `body_type_head`, `zero_shot_text`) with its file name,
  version, SHA-256, source, licence, input and output. The service checks every listed file
  against its hash and refuses to start if one is missing or altered.
- The model files and `manifest.json` are both written by `ml/spl_ml/export/export_all.py`
  (`ml/README.md`, step 7), the manifest's only writer; neither is edited by hand. After a
  retrain, evaluate the new weights and run the export again, then commit the manifest it
  wrote.
