"""
Selenium WebDriver fixtures for ShopLite functional tests.

Environment
  BASE_URL      URL of the frontend under test            (default http://frontend:5000)
  SELENIUM_URL  Remote WebDriver (selenium/standalone-chrome) (default http://selenium:4444/wd/hub)
  REPORT_DIR    where screenshots of failed tests are written (default reports)
"""
import os
import time
import urllib.request
from pathlib import Path

import pytest
from selenium import webdriver

BASE_URL = os.environ.get("BASE_URL", "http://frontend:5000").rstrip("/")
SELENIUM_URL = os.environ.get("SELENIUM_URL", "http://selenium:4444/wd/hub")
REPORT_DIR = Path(os.environ.get("REPORT_DIR", "reports"))
SCREENSHOT_DIR = REPORT_DIR / "screenshots"


def _wait_for(url, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=3):
                return
        except Exception:
            time.sleep(2)
    raise RuntimeError(f"{url} did not become ready within {timeout}s")


@pytest.fixture(scope="session")
def base_url():
    _wait_for(f"{BASE_URL}/health")
    return BASE_URL


@pytest.fixture(scope="session")
def driver(base_url):
    _wait_for(SELENIUM_URL.replace("/wd/hub", "") + "/status")
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    options.add_argument("--window-size=1280,900")
    options.add_argument("--no-sandbox")
    drv = webdriver.Remote(command_executor=SELENIUM_URL, options=options)
    drv.implicitly_wait(5)
    yield drv
    drv.quit()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """On failure, save a screenshot and attach it to the pytest-html report."""
    outcome = yield
    report = outcome.get_result()
    if report.when != "call" or not report.failed:
        return
    drv = item.funcargs.get("driver")
    if drv is None:
        return
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    path = SCREENSHOT_DIR / f"{item.name}.png"
    drv.save_screenshot(str(path))
    try:
        import pytest_html
        extras = getattr(report, "extras", [])
        extras.append(pytest_html.extras.png(drv.get_screenshot_as_base64()))
        extras.append(pytest_html.extras.url(drv.current_url))
        report.extras = extras
    except ImportError:
        pass
