# Browser test runner: Playwright browsers (1.49 / chromium-1148) + matching Python client.
FROM mcr.microsoft.com/playwright/python:v1.49.0-jammy
RUN pip install --no-cache-dir playwright==1.49.0
WORKDIR /e2e
