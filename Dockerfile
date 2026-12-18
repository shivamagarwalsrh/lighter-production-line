FROM python:3.12-slim

WORKDIR /app
COPY prod.py .

ENV PYTHONUNBUFFERED=1
CMD ["python", "prod.py"]
