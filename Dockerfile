FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV PIP_NO_CACHE_DIR=1

# Install Python dependencies
COPY requirements.txt .

RUN python -m pip install -r requirements.txt

# Copy application source code
COPY project ./project

# Prepare the persistent data directory
RUN mkdir -p /app/project/data

# FastAPI and Streamlit ports
EXPOSE 8000 8501

# Default backend command
CMD ["python", "-m", "uvicorn", "project.backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]