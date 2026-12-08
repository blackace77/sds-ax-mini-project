# OpsMate — 운영 장애 대응 런북 어시스턴트 (POST /query API 서버)
#
# 빌드:  docker build -t opsmate .
# 실행:  docker run --rm -p 8000:8000 --env-file .env opsmate
#        → http://localhost:8000/health , http://localhost:8000/docs
#
# - 자격 증명(.env)은 이미지에 넣지 않고 실행 시 --env-file 로만 전달합니다 (.dockerignore 에서 제외).
# - chroma_db/ 는 gitignore 대상이라 이미지에 없습니다. 컨테이너가 처음 뜰 때 run.sh 가
#   data/docs 를 적재합니다 (Bedrock 임베딩 호출, 컬렉션이 비어 있을 때만).
# - 체크포인터·장기 기억·trace·행동 기록(시뮬레이션)은 컨테이너 안(/app)에 쌓이므로,
#   컨테이너를 지우면 함께 사라집니다 (교육용 데모 기준).

FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PIP_NO_CACHE_DIR=1 \
    AWS_DEFAULT_REGION=us-east-1

# 일부 패키지(kiwipiepy, chroma 의존성 등)에 Linux 휠이 없을 때 소스 빌드를 위한 도구
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 의존성: 로컬(Python 3.14)에서 검증된 잠금 버전을 그대로 사용하되, Windows 전용 패키지는 제외합니다.
COPY requirements-lock.txt ./
RUN grep -v -E '^(pywin32|pywin32-ctypes)==' requirements-lock.txt > /tmp/requirements-linux.txt \
    && pip install -r /tmp/requirements-linux.txt

# 애플리케이션 (src·data·evaluation·scripts). .dockerignore 로 .env·.venv·실행 산출물은 제외됩니다.
COPY . .
RUN chmod +x run.sh

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=4)"

CMD ["./run.sh"]
