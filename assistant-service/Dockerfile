# 构建上下文为仓库根目录（在 deploy/docker-compose.agent.yml 中配置 context: ..）
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    FLAGS_use_mkldnn=0 \
    PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# 系统依赖：PaddleOCR 图像解码/OpenMP 所需运行库
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglib2.0-0 libgomp1 curl && rm -rf /var/lib/apt/lists/*

COPY assistant-service/requirements.txt /app/assistant-service/requirements.txt
COPY assistant-service/requirements-ocr.txt /app/assistant-service/requirements-ocr.txt
RUN pip install --no-cache-dir -r /app/assistant-service/requirements.txt \
    && pip install --no-cache-dir -r /app/assistant-service/requirements-ocr.txt

COPY assistant-service /app/assistant-service
COPY form_fill_mcp /app/form_fill_mcp
ENV PYTHONPATH=/app:/app/assistant-service
WORKDIR /app/assistant-service

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 CMD python -c "import httpx;httpx.get('http://127.0.0.1:8000/health',timeout=3).raise_for_status()"
CMD ["python", "scripts/run-assistant.py", "--host", "0.0.0.0", "--port", "8000"]
