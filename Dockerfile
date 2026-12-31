FROM python:3.13-slim
WORKDIR /app
COPY requirements.lock .
RUN python -m pip install --no-cache-dir -r requirements.lock
COPY agent/ agent/
COPY data/seed_accounts.json data/follow_up.json data/
COPY evals/golden_cases.json evals/
COPY main.py .
USER 65532
ENTRYPOINT ["python", "main.py", "--db", "/tmp/reviews.sqlite"]
