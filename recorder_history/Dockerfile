FROM python:3.13-alpine
WORKDIR /app
COPY config.yaml ./
COPY requirements.txt ./
RUN apk add --no-cache tzdata
RUN pip install --no-cache-dir -r requirements.txt
COPY database.py ha_recorder.py inventory.py jobs.py maintenance.py recorder.py schedules.py server.py ./
COPY web ./web
CMD ["python", "-u", "server.py"]
