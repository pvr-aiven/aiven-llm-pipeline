FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# bake the encoder into the image so a cold start does not download it
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')"
COPY app app
COPY eval eval
EXPOSE 8080
# ROLE selects the program: fetcher | worker | api | eval
CMD ["python", "-m", "app.main"]
