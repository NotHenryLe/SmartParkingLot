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
# aiomqtt stays below 3: the backend's and the mock's reconnect handling was
# verified against 2.5.1's Client enter/exit behaviour (plan 2a task 7).
# sqlalchemy stays below 2.1: 2.1 no longer installs greenlet on its own (it moved
# to the sqlalchemy[asyncio] extra), so an image built from this list crashed at
# the first `sqlalchemy.ext.asyncio` import. 2.0.x is what the tests ran against.
RUN pip install \
      "fastapi>=0.115" "uvicorn[standard]>=0.32" "sqlmodel>=0.0.22" \
      "sqlalchemy>=2.0.36,<2.1" "asyncpg>=0.30" "psycopg[binary]>=3.2" \
      "alembic>=1.14" "pydantic>=2.9,<3" "pydantic-settings>=2.6" \
      "aiomqtt>=2.3,<3" "redis>=5.2" "pyjwt>=2.10" "passlib[bcrypt]>=1.7.4" \
      "bcrypt<4.1" "python-multipart>=0.0.17" "httpx>=0.28" "pillow>=11.0" \
      "pytest>=8.3" "pytest-asyncio>=0.24"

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
