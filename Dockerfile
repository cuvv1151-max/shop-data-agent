# docker build -t shop-data-agent .
# docker run -p 8000:8000 -e DASHSCOPE_API_KEY -e DASHSCOPE_WORKSPACE shop-data-agent      then open http://127.0.0.1:8000
FROM python:3.13-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1
COPY requirements.txt constraints.txt ./
RUN pip install --no-cache-dir -r requirements.txt -c constraints.txt
COPY shop shop
COPY sql sql
COPY knowledge knowledge
RUN python -m shop.build
EXPOSE 8000
CMD ["python", "-m", "shop.web", "--host", "0.0.0.0"]
