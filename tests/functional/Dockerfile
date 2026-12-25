# Lightweight test-runner image for the Selenium functional tests.
# The browser itself runs in the selenium/standalone-chrome container (Remote WebDriver).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /tests
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["pytest", "-v", "--junitxml=reports/functional-junit.xml", "--html=reports/functional-report.html", "--self-contained-html"]
