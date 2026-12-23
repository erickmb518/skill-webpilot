FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Production: NEXSTUDIO_JWKS_URL=https://<nexstudio>/.well-known/nexstudio-skills-jwks.json (set in the deployment).
RUN useradd --create-home --uid 10001 skill
USER skill
EXPOSE 8000
CMD ["python", "app.py"]
