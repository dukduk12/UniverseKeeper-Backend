# Use the standard Python 3.13 slim image
FROM python:3.13-slim-bookworm AS builder

WORKDIR /app

# Install uv via pip
RUN pip install --no-cache-dir uv

# Enable bytecode compilation
ENV UV_COMPILE_BYTECODE=1

# Copy only the files needed to install dependencies
COPY pyproject.toml ./

# Install dependencies using uv pip/sync
RUN uv pip install -r pyproject.toml --system

# Copy the rest of the project
COPY . .

# Use the official Python slim runtime image
FROM python:3.13-slim-bookworm

WORKDIR /app

# Install uv in the runtime image too
RUN pip install --no-cache-dir uv

# Copy installed dependencies and project files
COPY --from=builder /usr/local/lib/python3.13/site-packages /usr/local/lib/python3.13/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin
COPY --from=builder /app /app

# Expose FastAPI backend port and Streamlit frontend port
EXPOSE 8000
EXPOSE 8501

# Default command (can be overridden in docker-compose.yml)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
