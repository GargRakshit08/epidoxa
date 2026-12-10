FROM python:3.13-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir fastapi uvicorn pydantic python-multipart numpy pandas scikit-learn scipy networkx google-genai

COPY epidoxa/ ./epidoxa/
COPY web/ ./web/
COPY config/ ./config/
COPY scripts/ ./scripts/

EXPOSE 8080

CMD ["sh", "-c", "uvicorn epidoxa.api:app --host 0.0.0.0 --port ${PORT:-8080}"]
