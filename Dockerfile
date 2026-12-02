FROM python:3.12-slim
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
EXPOSE 8080
RUN useradd --system --no-create-home zacks
USER zacks
CMD ["gunicorn", "--workers", "2", "--threads", "2", "--bind", "0.0.0.0:8080", "app:app"]
