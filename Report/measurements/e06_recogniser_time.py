#!/usr/bin/env python3
"""E6 - how long one photo takes in the recogniser's container, as shipped: CPU only, one photo at a time.

    python Report/measurements/e06_recogniser_time.py        # after e07_photos.py and stack.py up

Each photo of E7 is sent twice, at 1920 x 1080 and enlarged to 4000 x 2250, one after another, on an
otherwise idle machine; then four at once, as when all four gates take a photo in the same second.
"""

import io
import json
import time
from concurrent.futures import ThreadPoolExecutor

import common
import httpx
import stack
from PIL import Image

SIZES = {"1920x1080": (1920, 1080), "4000x2250": (4000, 2250)}
N, WARM_UP, ROUNDS = 40, 5, 10


def main() -> int:
    http = httpx.Client(base_url=stack.state()["recognizer"], timeout=60)
    files = sorted((stack.WORK / "e07").glob("honest-*-in.jpg"))[:N]
    assert len(files) == N, len(files)

    def analyse(photo: bytes) -> tuple[float, dict]:
        start = time.perf_counter()
        answer = http.post("/v1/analyze", files={"image": ("p.jpg", photo, "image/jpeg")}).raise_for_status()
        return time.perf_counter() - start, answer.json()

    out = {}
    for name, size in SIZES.items():
        photos = []
        for file in files:
            buffer = io.BytesIO()
            Image.open(file).resize(size, Image.Resampling.LANCZOS).save(buffer, "JPEG", quality=90)
            photos.append(buffer.getvalue())
        for photo in photos[:WARM_UP]:
            analyse(photo)
        answers = [analyse(photo) for photo in photos]
        steps = sorted({k for _, a in answers for k in a["timings_ms"]})
        out[name] = {
            "seconds": common.spread([s for s, _ in answers]),
            "file_kb": common.spread([len(p) / 1000 for p in photos]),
            "steps_ms": {k: common.spread([a["timings_ms"].get(k, 0.0) for _, a in answers]) for k in steps},
        }
        with ThreadPoolExecutor(4) as pool:
            together = [s for r in range(ROUNDS) for s, _ in pool.map(analyse, photos[4 * r % N:4 * r % N + 4])]
        out[name]["four_at_once_seconds"] = common.spread(together)
    common.save("e06_recogniser_time", {**common.stamp("Report/measurements/e06_recogniser_time.py"),
                                        "evidence": "timing on the development PC, in the container", "sizes": out})
    print(json.dumps({k: (v["seconds"], v["four_at_once_seconds"]) for k, v in out.items()}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
