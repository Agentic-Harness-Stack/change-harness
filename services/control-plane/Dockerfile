# Minimal foundation image for the future Change Harness control plane.
#
# The image builds and imports the offline host adapters only.  There is no
# HTTP server entrypoint yet; remote UI and outbound host writes are future
# work.  Build from the repository root so the local change_harness contract is
# included without fetching an unpublished package:
#
#   docker build -f services/control-plane/Dockerfile \
#     -t change-harness-control-plane .

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

COPY src/change_harness /app/change_harness
COPY services/control-plane /app/control-plane

# Install only the control-plane package; its change-harness dependency is
# provided from the local source tree above, not from a package index.
RUN pip install --no-cache-dir --no-deps /app/control-plane

EXPOSE 8000

# No server module exists yet.  Importing the package keeps the image honest:
# it proves the contract and adapter foundation shipped, without pretending a
# control-plane API is listening on port 8000.
CMD ["python", "-c", "import change_harness.host_contract; import control_plane; import control_plane.hosts"]
