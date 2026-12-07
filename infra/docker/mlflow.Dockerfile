# MLflow tracking server with PostgreSQL and S3 drivers (the official image ships without them).
FROM ghcr.io/mlflow/mlflow:v3.18.0
RUN pip install --no-cache-dir "psycopg2-binary==2.9.*" "boto3==1.43.*" \
 && useradd --system --uid 10001 --create-home --home-dir /home/mlflow mlflow
# Non-root with a writable home: MLflow's job executor writes state under $HOME and exits silently otherwise.
USER mlflow
ENV HOME=/home/mlflow
