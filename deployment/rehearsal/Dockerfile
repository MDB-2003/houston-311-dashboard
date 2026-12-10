FROM node:24-bookworm-slim AS node
FROM python:3.14-slim-bookworm
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm
WORKDIR /opt/city
COPY . .
RUN python -m venv backend/.venv && backend/.venv/bin/pip install --no-cache-dir -r backend/requirements.txt pandas==3.0.6 && npm ci --ignore-scripts && backend/.venv/bin/python -m deployment.rehearsal.build_bundles && backend/.venv/bin/pip freeze > /opt/city/python-installed.txt
ENV PYTHONDONTWRITEBYTECODE=1
ENV ASSISTANT_PROVIDER=mock
HEALTHCHECK --interval=5s --timeout=30s --start-period=15s --retries=3 CMD ["/opt/city/backend/.venv/bin/python", "-m", "deployment.rehearsal.service", "health"]
ENTRYPOINT ["/opt/city/backend/.venv/bin/python", "-m", "deployment.rehearsal.service"]
CMD ["serve"]
