FROM python:3.13.18-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3
WORKDIR /opt/vitrous
ENV PYTHONDONTWRITEBYTECODE="1" PYTHONUNBUFFERED="1" ATELIER_DATA="/data" ATELIER_PORT="8771"
COPY --chown=10001:10001 app/ ./
RUN mkdir -p /data && chown 10001:10001 /data
USER 10001:10001
VOLUME ["/data"]
HEALTHCHECK --interval=20s --timeout=4s --retries=3 CMD python3 -B -c "import os,urllib.request; urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:'+os.environ.get('ATELIER_PORT','8771')+'/api/health',timeout=3).read()"
ENTRYPOINT ["python3", "-B", "server.py"]
