# CloudHawk image: used for the backend, the dashboard and the sample fleet (different commands in docker-compose.yml)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install dependencies first so Docker can cache this layer
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Run as a normal user, not root. /app/data holds the database and trained model.
RUN useradd --create-home cloudhawk \
    && mkdir -p /app/data \
    && chown -R cloudhawk:cloudhawk /app
USER cloudhawk

EXPOSE 8000 8501

# Default command = backend. docker-compose.yml overrides it for the other services.
CMD ["python", "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
