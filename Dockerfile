FROM python:3.12.10-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app
COPY . .
CMD ["python", "-m", "bond_engine", "run", "--input", "data/sample", "--output", "out"]
