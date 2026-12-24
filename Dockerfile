FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 RESEARCH_OS_DB=/data/lab.db
WORKDIR /app
COPY requirements-server.txt .
RUN python -m pip install --no-cache-dir --require-hashes -r requirements-server.txt \
    && useradd -u 10001 -M -s /usr/sbin/nologin research \
    && mkdir /data && chown research:research /data && chmod 700 /data
COPY problems.py delegations.py server.py lab_access.py worker.py campaign.py gateway.py evidence.py comparison.py fleet.py fleet_usage.py contribution_policy.py objectives.py reasoning.py library_review.py node.py harness_store.py knowledge.py pairing.py sessions.py handoffs.py capacity.py publication.py dashboard.py google_identity.py managed_auth.py session_runner.py companion.py experiments.py sandbox_run.py research_loop.py ./
COPY static/ static/
COPY examples/research.md examples/research.md
USER research
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=3s CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/healthz', timeout=2)"
CMD ["python","-m","uvicorn","gateway:create_app","--factory","--host","0.0.0.0","--port","8000","--no-proxy-headers","--no-access-log","--limit-concurrency","40","--timeout-keep-alive","5"]
