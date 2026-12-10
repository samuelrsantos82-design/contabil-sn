# Para levar à nuvem: docker build -t contabil-sn . && docker run -p 8765:8765 contabil-sn
FROM node:22-slim AS web
WORKDIR /src/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ .
COPY --from=web /src/backend/app/static ./app/static
# Na nuvem o login fica sempre ligado
ENV CONTABIL_HOST=0.0.0.0 CONTABIL_DATA_DIR=/data CONTABIL_LOGIN=true
VOLUME /data
EXPOSE 8765
CMD ["python", "iniciar.py"]
