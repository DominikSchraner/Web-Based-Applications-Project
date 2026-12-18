FROM python:3.12-slim

WORKDIR /code

# Install Python dependencies first so Docker layer caching speeds up rebuilds
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code and OpenAPI/sample seed data
COPY app ./app
COPY docs ./docs

# Default SQLite volume directory when DATABASE_URL is not set
ENV DATA_DIR=/data
RUN mkdir -p /data

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
