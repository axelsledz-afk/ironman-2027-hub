FROM python:3.12-slim

WORKDIR /app

COPY plan_generator.py server.py ./
COPY static/ ./static/

RUN mkdir -p /data

ENV PORT=8765
ENV IRONMAN_DB_PATH=/data/ironman.db
ENV PYTHONUNBUFFERED=1

EXPOSE 8765

CMD ["python3", "server.py"]
