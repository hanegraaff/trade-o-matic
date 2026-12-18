FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp
WORKDIR /opt/tape-deck
COPY pyproject.toml ./
COPY src/ ./src/
# The slim image has no C compiler; resolve turbohtml to a compatible wheel.
RUN python -m pip install --no-cache-dir --only-binary=turbohtml '.[research]' 'jupyterlab==4.6.7'
COPY research/getting_started.ipynb ./
RUN mkdir /notebooks
WORKDIR /notebooks
USER 1000:1000
EXPOSE 8888
CMD ["jupyter", "lab", "--ServerApp.ip=0.0.0.0", "--ServerApp.port=8888", "--ServerApp.port_retries=0", "--ServerApp.root_dir=/notebooks", "--ServerApp.open_browser=False", "--ServerApp.allow_unauthenticated_access=False", "--LabApp.extension_manager=readonly"]
