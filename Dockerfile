# The public demo: sample data only. To use Job Finder for real, run it on your own computer.
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    JOBFINDER_DEMO=1 \
    JOBFINDER_HOSTED=1 \
    JOBFINDER_DATA_DIR=/tmp/jobfinder

WORKDIR /srv
COPY requirements-demo.txt .
RUN pip install --no-cache-dir -r requirements-demo.txt
COPY app ./app
COPY static ./static
RUN python -m compileall -q app && useradd --no-create-home demo

USER demo
EXPOSE 8080
CMD ["uvicorn", "--factory", "app.hosted:create", "--host", "0.0.0.0", "--port", "8080", "--no-server-header", "--log-level", "warning"]
