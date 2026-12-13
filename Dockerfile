FROM python:3.11-slim

WORKDIR /app

# 依赖分层缓存
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制应用代码（.dockerignore 排除运行期数据库文件）
COPY . .

# 数据目录：SQLite 通过 DB_PATH 环境变量指向可挂载持久卷
ENV DB_PATH=/data/exchange_rate.db
RUN mkdir -p /data

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
