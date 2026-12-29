FROM node:22-slim
RUN apt-get update && apt-get install -y python3 ca-certificates && npm i -g @railway/cli
WORKDIR /app
COPY *.py ./
CMD ["python3", "-u", "main.py"]
