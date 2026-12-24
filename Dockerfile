FROM python:3.13-slim
WORKDIR /srv
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd --system trafo
USER trafo
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:api --host 0.0.0.0 --port 8000"]
