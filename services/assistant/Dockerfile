FROM python:3.15.3-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py faq.txt ./
# "prompts" is a named build context: prompts/assistant/ at the repo root (see scripts/build.sh)
COPY --from=prompts . prompts/
USER 1000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
