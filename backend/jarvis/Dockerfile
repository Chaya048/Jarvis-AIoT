FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MPLCONFIGDIR=/tmp/matplotlib \
    HF_HOME=/models

WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY jarvis ./jarvis

# Whisper weights are downloaded on first use into /models (mount a volume to keep them).
VOLUME ["/models", "/data"]
ENV JARVIS_DATA_DIR=/data

CMD ["python", "-m", "jarvis"]
