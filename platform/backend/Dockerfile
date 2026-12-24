# Build context is platform/, not platform/backend/, because the image needs
# shared/sp_schemas as well: the backend imports the same contract package the
# edge nodes install (doc 06 section 3).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    LANG=C.UTF-8

WORKDIR /app

RUN apt-get update \
 && apt-get install -y --no-install-recommends curl \
 && rm -rf /var/lib/apt/lists/*

# The contract first, and as its own layer: it changes far less often than the
# handlers, so editing a route does not reinstall the dependency tree.
COPY shared/sp_schemas /opt/sp_schemas
RUN pip install /opt/sp_schemas

COPY backend/pyproject.toml /app/pyproject.toml
RUN pip install --no-deps -e . 2>/dev/null || true
# The same pins as backend/pyproject.toml's dependencies, plus pytest and
# pytest-asyncio from its dev extra; the reason for each is there, and
# tests/test_dependency_pins.py fails when the two lists differ. They are listed
# here rather than installed from the pyproject so that this layer stays cached
# until a pin changes. Each stops below the next minor, so this image, CI and the
# host venv run the versions the gates passed with: a floating Starlette (1.10
# in CI, 1.6 on the host) hung CI on 2026-11-26.
RUN pip install \
      "fastapi>=0.165.2,<0.165.3" "starlette>=1.10,<1.11" \
      "uvicorn[standard]>=0.54,<0.55" "sqlmodel>=0.0.50,<0.0.51" \
      "sqlalchemy>=2.0.36,<2.1" "asyncpg>=0.32,<0.33" "psycopg[binary]>=3.3,<3.4" \
      "alembic>=1.20,<1.21" "pydantic>=2.14,<2.15" "pydantic-settings>=2.16,<2.17" \
      "aiomqtt>=2.5.1,<2.6" "redis>=8.2,<8.3" "pyjwt>=2.15,<2.16" \
      "passlib[bcrypt]>=1.7.4,<1.8" "bcrypt>=4.0.1,<4.1" \
      "python-multipart>=0.0.34,<0.0.35" "httpx>=0.29,<0.30" "pillow>=13.0,<13.1" \
      "pyyaml>=6.0,<6.1" \
      "pytest>=9.2,<9.3" "pytest-asyncio>=1.5,<1.6"

# gen_nodes.load_nodes() reads nodes.yaml from Path(__file__).parents[2], which
# is platform/ on the host and / in here, and scripts.seed calls it in this
# image. Kept below the pip layers so adding a node does not reinstall them.
COPY nodes.yaml /nodes.yaml

COPY backend/ /app/

RUN chmod +x /app/entrypoint.sh

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=5s --start-period=40s --retries=5 \
  CMD curl -fsS http://localhost:8000/health || exit 1

ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
