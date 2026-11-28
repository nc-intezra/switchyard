FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY pyproject.toml ./
COPY switchyard ./switchyard
RUN pip install --no-cache-dir .

COPY alembic.ini ./
COPY migrations ./migrations

RUN useradd --system --uid 10001 switchyard
USER switchyard

EXPOSE 8000
# Apply migrations, then serve.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn --factory switchyard.main:app --host 0.0.0.0 --port 8000 --proxy-headers"]
