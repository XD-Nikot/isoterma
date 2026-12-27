FROM python:3.12-slim-bookworm@sha256:139b4d7d7a59d354cc889099e972f4b3e1652b71ee03209024e74c76660d8ac7
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1 OPENBLAS_NUM_THREADS=1 HOME=/tmp
WORKDIR /app
COPY requirements.txt requirements-linux.txt ./
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && apt-get clean && python -m pip install --no-cache-dir -r requirements-linux.txt && mkdir -p /data && chown 10001:10001 /data
COPY app.py climate.py reports.py verification.py public_api.py weather.py test_climate.py ./
COPY tools ./tools
COPY static ./static
COPY 1C ./1C
COPY data ./data
COPY tests ./tests
USER 10001:10001
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD ["python","-c","import urllib.request as u; u.urlopen('http://127.0.0.1:8765/api/health',timeout=4).read()"]
CMD ["python","app.py","--container","--no-browser","--port","8765","--home","/data"]
