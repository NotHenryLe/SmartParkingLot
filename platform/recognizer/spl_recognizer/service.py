"""The recognizer's HTTP service: one endpoint around ``pipeline.analyze``.

It measures and does not judge (spec section 5.2): the backend decides what the numbers mean.
Run with ``uvicorn spl_recognizer.service:create_app --factory --host 0.0.0.0 --port 8000``.
"""

import logging
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Annotated

import anyio
from fastapi import FastAPI, File, HTTPException, UploadFile
from sp_schemas.recognition import AnalyzeResult, RecognizerHealth

from spl_recognizer.pipeline import ImageError, Models, ModelsError, analyze

logger = logging.getLogger("spl_recognizer")

MAX_UPLOAD_BYTES = 25 * 1024 * 1024


def create_app(
    models_dir: Path | None = None,
    analyze_fn: Callable[[bytes], AnalyzeResult] | None = None,
) -> FastAPI:
    """Build the service.

    With ``analyze_fn`` the models are not loaded, which is how the tests run. Without it the
    lifespan loads them and a ``ModelsError`` stops the process, so the container exits and its
    log names the missing or mismatched files.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # One image at a time: memory stays bounded, and the queue waits in the callers.
        app.state.limiter = anyio.CapacityLimiter(1)
        app.state.versions = {}
        if analyze_fn is not None:
            app.state.analyze = analyze_fn
        else:
            directory = models_dir or Path(os.environ.get("MODELS_DIR", "/models"))
            try:
                models = Models.load(directory)
            except ModelsError:
                logger.exception("The recognizer cannot start: models are missing or do not match")
                raise
            app.state.versions = dict(models.versions)
            app.state.analyze = partial(analyze, models)
        yield

    app = FastAPI(title="Smart Parking Lot recognizer", lifespan=lifespan)

    @app.post("/v1/analyze", response_model=AnalyzeResult)
    async def analyze_image(image: Annotated[UploadFile, File()]) -> AnalyzeResult:
        data = await image.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Image is larger than 25 MB")
        try:
            return await anyio.to_thread.run_sync(
                app.state.analyze, data, limiter=app.state.limiter
            )
        except ImageError:
            raise HTTPException(
                status_code=422, detail="Not a readable JPEG, PNG or WebP image"
            ) from None

    @app.get("/health", response_model=RecognizerHealth)
    async def health() -> RecognizerHealth:
        return RecognizerHealth(status="ok", models=app.state.versions)

    return app
