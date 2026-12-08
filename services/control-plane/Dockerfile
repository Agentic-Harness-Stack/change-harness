# Minimal foundation image for the future Change Harness control plane.
#
# The image builds and imports the offline host adapters only.  There is no
# HTTP server entrypoint yet; remote UI and outbound host writes are future
# work.  Build from this directory:
#
#   docker build -t change-harness-control-plane services/control-plane

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY control_plane ./control_plane

RUN pip install --no-cache-dir .

EXPOSE 8000

# No server module exists yet.  Importing the package keeps the image honest:
# it proves the contract and adapter foundation shipped, without pretending a
# control-plane API is listening on port 8000.
CMD ["python", "-c", "import control_plane; import control_plane.hosts"]
