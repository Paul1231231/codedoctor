FROM python:3.12-slim

# Create unprivileged user with no login shell
RUN useradd --create-home --shell /usr/sbin/nologin sandboxuser

# Install only what is required to run Python unit tests
RUN pip install --no-cache-dir pytest==8.3.4

WORKDIR /workspace
USER sandboxuser
