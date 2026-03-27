FROM python:3.11-slim

# Install Node.js 20 (tar.gz, no xz needed) + openssl for Prisma engine
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates openssl libatomic1 \
    && curl -fsSL https://nodejs.org/dist/v20.18.0/node-v20.18.0-linux-x64.tar.gz \
       | tar -xz --strip-components=1 -C /usr/local \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install Playwright Chromium + its OS dependencies
RUN playwright install --with-deps chromium

COPY . .

# Generate Prisma client
RUN python -m prisma generate

EXPOSE 8000

CMD ["python", "-m", "api.server"]
