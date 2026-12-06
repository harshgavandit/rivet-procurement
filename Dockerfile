FROM python:3.14-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --uid 10001 rivet
COPY backend ./backend
USER rivet
CMD ["uvicorn","backend.api:app","--host","0.0.0.0","--port","8000","--no-access-log"]
