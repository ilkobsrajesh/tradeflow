# Only the environment for evals/run.py. scripts/eval.sh copies the code and the golden set in at run time.
FROM python:3.15.3-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
USER 1000
CMD ["sleep", "infinity"]
