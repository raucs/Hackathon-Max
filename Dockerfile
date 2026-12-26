FROM python:3.13-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd -m app && mkdir -p data && chown app data
USER app
VOLUME /srv/data
EXPOSE 8000
CMD ["python", "run.py"]
