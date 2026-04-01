FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        python3 \
        python3-pip \
        python3-venv \
        build-essential \
        gcc \
        gfortran \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY acm /app/acm

RUN python3 -m pip install --no-cache-dir -r /app/acm/backend/requirements.txt

WORKDIR /app/acm
EXPOSE 8000

CMD ["python3", "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
