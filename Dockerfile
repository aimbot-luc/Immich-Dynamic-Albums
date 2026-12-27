FROM python:3.12-slim-bookworm

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip3 install --no-cache-dir -r /app/requirements.txt

COPY dynamic-albums.py /app/dynamic-albums.py

CMD ["python", "/app/dynamic-albums.py"]
