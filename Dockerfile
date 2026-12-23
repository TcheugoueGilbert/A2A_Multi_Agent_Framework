FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY a2a ./a2a
RUN pip install --no-cache-dir .
# Core has no dependencies; the image runs the CLI.
ENTRYPOINT ["python", "-m", "a2a"]
CMD ["run", "happy_path"]
