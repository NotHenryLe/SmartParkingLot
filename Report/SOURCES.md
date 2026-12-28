# Sources of the numbers in the report

Written by `measurements/sources.py`; do not edit. Three kinds of number stand in the report:

- **Measured numbers** come from `measurements/results/*.json` through `numbers.tex`, whose comments name the file.
- **Design numbers** are listed here with the line that sets them, at commit `c1c8819`;
  those of the box (`edge/ceiling_box/`) at `87a3f63` and those of the simulator (`sim/unity/`) at `5dcd4f7`, both later.
- **Numbers from the literature** stand beside their citation. Each source was opened again on 26 December 2026,
  those on the accuracy of occupancy networks on 27 December.

| Number | Value | Line |
|---|---|---|
| Tap waits for a photo being read | 5 s | `platform/backend/app/config.py:71` |
| Tap waits for a photo not yet arrived | 5 s | `platform/backend/app/config.py:73` |
| All waits of a tap together | 20 s | `platform/backend/app/services/gate_taps.py:22` |
| Same plate again counts as the previous vehicle | 30 s | `platform/backend/app/services/session_rules.py:83` |
| Recogniser timeout | 30 s | `platform/backend/app/config.py:68` |
| A photo without a card expires | 60 s | `platform/backend/app/config.py:105` |
| Barrier closes by itself | 15 s | `platform/backend/app/config.py:106` |
| Bay link window, from | 5 s | `platform/backend/app/config.py:117` |
| Bay link window, to | 120 s | `platform/backend/app/config.py:118` |
| Memory for message numbers | 10 min | `platform/backend/app/config.py:120` |
| Board turns grey | 30 s | `platform/backend/app/config.py:104` |
| Database lock timeout | 5 s | `platform/backend/app/config.py:34` |
| Photos kept | 30 days | `platform/backend/app/config.py:124` |
| Device offline after silence | 18 s | `platform/backend/app/config.py:77` |
| Plate text: unreadable, unsure below | 0.70 | `platform/shared/sp_schemas/sp_schemas/recognition.py:431` |
| Plate text: sure from | 0.85 | `platform/shared/sp_schemas/sp_schemas/recognition.py:432` |
| Plate width, warn | 100 px | `platform/shared/sp_schemas/sp_schemas/recognition.py:441` |
| Plate width, fail | 60 px | `platform/shared/sp_schemas/sp_schemas/recognition.py:442` |
| Sharpness, warn | 750 | `platform/shared/sp_schemas/sp_schemas/recognition.py:443` |
| Sharpness, fail | 300 | `platform/shared/sp_schemas/sp_schemas/recognition.py:444` |
| Brightness, warn | 0.40 | `platform/shared/sp_schemas/sp_schemas/recognition.py:445` |
| Brightness, fail | 0.25 | `platform/shared/sp_schemas/sp_schemas/recognition.py:446` |
| Blown-out pixels, warn | 0.35 | `platform/shared/sp_schemas/sp_schemas/recognition.py:447` |
| Blown-out pixels, fail | 0.60 | `platform/shared/sp_schemas/sp_schemas/recognition.py:448` |
| Tilt, warn | 10 degrees | `platform/shared/sp_schemas/sp_schemas/recognition.py:449` |
| Tilt, fail, one line | 20 degrees | `platform/shared/sp_schemas/sp_schemas/recognition.py:450` |
| Tilt, fail, two lines | 15 degrees | `platform/shared/sp_schemas/sp_schemas/recognition.py:451` |
| Similarity that holds a car, below | 0.70 | `platform/shared/sp_schemas/sp_schemas/recognition.py:463` |
| Similarity that counts as the same, from | 0.90 | `platform/shared/sp_schemas/sp_schemas/recognition.py:464` |
| Motorbikes held for low similarity | off | `platform/shared/sp_schemas/sp_schemas/recognition.py:466` |
| Truck kept unless pickup or van is sure | 0.85 | `platform/recognizer/spl_recognizer/pipeline.py:61` |
| Detection runs on a copy with long side | 1920 px | `platform/recognizer/spl_recognizer/pipeline.py:56` |
| Two plate rows from a gap of | 0.5 character heights | `platform/recognizer/spl_recognizer/plate_text.py:21` |
| Clusters of the colour step | 3 | `platform/recognizer/spl_recognizer/colour.py:108` |
| Embedding length | 768 | `platform/recognizer/models/manifest.json:250` |
| Body type is `other` below | 0.85 | `platform/recognizer/models/manifest.json:269` |
| Bay occupied from | 0.45 | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:91` |
| Bay free up to | 0.25 | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:92` |
| Camera reading every | 2 s | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:93` |
| Agreeing readings | 2 | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:94` |
| Out of | 3 | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:95` |
| Bay state repeated every | 60 s | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:101` |
| Heartbeat every | 5 s | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:102` |
| Simulated sound cone | 30 degrees | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:74` |
| Time between pulses | 60 ms | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:75` |
| Simulated box: pulses of a measurement | 5 | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:58` |
| Simulated box: between two measurements | 2 s | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:59` |
| Simulated box: given up after | 10 s | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:63` |
| Simulated box: silent for this share of the time | 1/70 | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:69` |
| Simulated box: shortest silence | 40 s | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:70` |
| Simulated box: longest silence | 70 s | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:71` |
| Lost echoes | 2 % | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:81` |
| Margin of the distance rule | 0.5 m | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:85` |
| Shortest silence of a node | 40 s | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:53` |
| Longest silence of a node | 70 s | `sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs:54` |
| Sensor height | 2.4 m | `platform/backend/scripts/sensor_geometry.py:38` |
| Camera height over motorbikes | 4.5 m | `platform/backend/scripts/sensor_geometry.py:37` |
| Camera height over cars | 5.5 m | `platform/backend/scripts/sensor_geometry.py:43` |
| Events of bays kept | 1 year | `platform/backend/alembic/versions/0001_initial.py:42` |
| Events of bays compressed after | 7 days | `platform/backend/alembic/versions/0010_compress_slot_events.py:25` |
| Messages the broker keeps for a client | 1,000 | `platform/mosquitto/mosquitto.conf:23` |
| Box: pulses of a measurement | 5 | `edge/ceiling_box/firmware/main/app_main.c:24` |
| Box: between two pulses | 60 ms | `edge/ceiling_box/firmware/main/sonar.c:12` |
| Box: between two measurements | 2 s | `edge/ceiling_box/bridge/box_bridge/config.py:142` |
| Box: nearer than the floor by | 0.5 m | `edge/ceiling_box/bridge/box_bridge/config.py:17` |
| Box: votes that must agree | 2 | `edge/ceiling_box/bridge/box_bridge/voting.py:9` |
| Box: votes looked at | 3 | `edge/ceiling_box/bridge/box_bridge/voting.py:8` |
| Box: turns in a period | 6 | `edge/ceiling_box/bridge/box_bridge/turns.py:9` |
| Box: turns between the rows of a finger | 3 | `edge/ceiling_box/bridge/box_bridge/turns.py:24` |
| Requirements: functional, non-functional, constraints | 104, 12, 7 | `docs/02-requirements.md:30` |
| Database migrations | 10 | `platform/backend/alembic/versions/` |
