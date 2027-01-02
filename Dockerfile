# 1) React panel
FROM node:26-slim AS panel
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --ignore-scripts
COPY frontend/ ./
RUN npm run build

# 2) Uygulama: web, worker ve setup aynı imajı farklı komutla çalıştırır (docker-compose.yml)
FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv
COPY requirements.lock.txt ./
RUN pip install --no-cache-dir -r requirements.lock.txt
COPY alembic.ini ./
COPY migrations/ migrations/
COPY app/ app/
COPY seed/ seed/
COPY skills/ skills/
COPY eval/ eval/
COPY --from=panel /src/dist frontend/dist/
# Kod root'un, süreç değil: ele geçirilen süreç kodu değiştiremez. Seed yalnızca eval/data'ya yazar.
RUN useradd --no-create-home opsagent && chown -R opsagent eval/data
USER opsagent
EXPOSE 8010
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8010"]
