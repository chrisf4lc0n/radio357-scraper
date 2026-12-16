FROM mirror.gcr.io/library/python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir fastapi uvicorn requests
WORKDIR /app
COPY app/ /app/
CMD ["python", "recorder.py"]
