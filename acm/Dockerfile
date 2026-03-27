FROM ubuntu:22.04
ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y \
    python3 python3-pip python3-dev \
    nodejs npm curl build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Backend dependencies first (cache layer)
COPY backend/requirements.txt backend/
RUN pip3 install --no-cache-dir -r backend/requirements.txt

# Frontend build
COPY frontend/package.json frontend/package-lock.json* frontend/
RUN cd frontend && npm ci --legacy-peer-deps && cd ..
COPY frontend/ frontend/
RUN cd frontend && npm run build

# Copy backend source
COPY backend/ backend/
COPY data/ data/

EXPOSE 8000
CMD ["python3", "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
