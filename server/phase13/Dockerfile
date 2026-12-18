FROM python:3.12-slim
WORKDIR /srv
RUN pip install --no-cache-dir 'aiohttp>=3.12,<4' 'asyncpg>=0.30,<1' 'qrcode>=8,<9'
COPY mobile/android-lan/pqc_lan.py mobile/android-lan/pqc_net.py server/phase13/relay.py ./
USER 10001
CMD ["python", "-Bu", "relay.py"]
