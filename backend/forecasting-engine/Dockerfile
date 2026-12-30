FROM python:3.11-slim

WORKDIR /app

# Copy ML forecasting modules from project root
COPY ml/forecasting/ ./ml/forecasting/

# Copy service files
COPY backend/forecasting-engine/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/forecasting-engine/main.py .

EXPOSE 8010
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8010"]
