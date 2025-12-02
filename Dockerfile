FROM python:3.10-slim

WORKDIR /app

# system deps for audio/pydub
RUN apt-get update && apt-get install -y ffmpeg && apt-get clean

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN chmod +x build.sh

CMD ["./build.sh"]
