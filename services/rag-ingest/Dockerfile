FROM python:3.15.3-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py .
# "knowledge" is a named build context: knowledge/ at the repo root (see scripts/build.sh)
COPY --from=knowledge . knowledge/
USER 1000
CMD ["python", "main.py"]
