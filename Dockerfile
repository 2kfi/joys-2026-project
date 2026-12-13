FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY hakeem ./hakeem

RUN mkdir -p /data
ENV HAKEEM_DATABASE_PATH=/data/hakeem.sqlite3

EXPOSE 8080

CMD ["uvicorn", "hakeem.main:app", "--host", "0.0.0.0", "--port", "8080"]
