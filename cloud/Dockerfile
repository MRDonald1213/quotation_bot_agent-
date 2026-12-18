FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src OMP_THREAD_LIMIT=1
WORKDIR /app
COPY cloud/requirements.txt /app/cloud/
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng fonts-dejavu-core ca-certificates && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir -r cloud/requirements.txt
COPY src/freight_agent /app/src/freight_agent
COPY mock_data/Supplier_Master_Database.csv /app/mock_data/
COPY cloud /app/cloud
RUN useradd -m pilot && mkdir /app/data && chown pilot:pilot /app/data
USER pilot
CMD ["python", "-m", "cloud.run"]
