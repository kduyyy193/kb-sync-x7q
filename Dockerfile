FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY scraper.py store.py main.py ./
# Runs once and exits 0 on success (non-zero if any upload failed).
CMD ["python", "main.py"]
