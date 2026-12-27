FROM python:3.12-slim
WORKDIR /app
COPY app.py brands.json ./
COPY rescue ./rescue
COPY web ./web
ENV PORT=8000 DB_PATH=/data/pilot.sqlite3 DEMO_MODE=false
RUN mkdir -p /data
EXPOSE 8000
CMD ["python", "app.py"]
