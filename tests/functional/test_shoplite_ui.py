"""
End-to-end user workflows for ShopLite, driven through a real browser (Selenium WebDriver).

Every test exercises all three microservices + PostgreSQL:
  browser -> frontend -> product-service / order-service -> product-service -> PostgreSQL
"""
import uuid

from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait


def wait(driver, timeout=10):
    return WebDriverWait(driver, timeout)


def stock_of(driver, product_id):
    return int(driver.find_element(By.CSS_SELECTOR, f"#product-{product_id} .stock").text)


def place_order(driver, base_url, product_name, quantity, customer):
    driver.get(base_url + "/")
    Select(driver.find_element(By.ID, "product-select")).select_by_visible_text(product_name)
    qty = driver.find_element(By.ID, "quantity")
    qty.clear()
    qty.send_keys(str(quantity))
    name = driver.find_element(By.ID, "customer")
    name.clear()
    name.send_keys(customer)
    driver.find_element(By.ID, "place-order").click()
    return wait(driver).until(EC.visibility_of_element_located((By.ID, "message"))).text


def test_home_page_loads(driver, base_url):
    driver.get(base_url + "/")
    assert "ShopLite" in driver.title
    assert driver.find_element(By.ID, "logo").text == "ShopLite"
    assert driver.find_element(By.ID, "app-version").text.startswith("v")


def test_product_catalogue_is_served_from_product_service(driver, base_url):
    driver.get(base_url + "/")
    rows = driver.find_elements(By.CSS_SELECTOR, "#products-table tbody tr")
    assert len(rows) >= 5
    names = [r.find_element(By.CSS_SELECTOR, ".name").text for r in rows]
    assert "Mechanical Keyboard" in names
    assert not driver.find_elements(By.ID, "backend-error")


def test_navigation_between_pages(driver, base_url):
    driver.get(base_url + "/")
    driver.find_element(By.ID, "nav-orders").click()
    wait(driver).until(EC.title_contains("Orders"))
    assert driver.find_element(By.ID, "orders-table").is_displayed()
    driver.find_element(By.ID, "nav-products").click()
    wait(driver).until(EC.title_contains("Products"))


def test_place_order_end_to_end(driver, base_url):
    customer = f"Selenium-{uuid.uuid4().hex[:6]}"
    driver.get(base_url + "/")
    stock_before = stock_of(driver, 2)

    message = place_order(driver, base_url, "Wireless Mouse", 2, customer)

    assert "placed" in message
    assert "Wireless Mouse" in message
    # redirected to the order history, which comes from order-service
    assert "/orders" in driver.current_url
    customers = [c.text for c in driver.find_elements(By.CSS_SELECTOR, "#orders-table .customer")]
    assert customer in customers
    # stock was reserved in product-service
    driver.get(base_url + "/")
    assert stock_of(driver, 2) == stock_before - 2


def test_order_rejected_when_stock_insufficient(driver, base_url):
    message = place_order(driver, base_url, "27-inch Monitor", 100000, "Greedy Buyer")
    assert "insufficient stock" in message
    assert "error" in driver.find_element(By.ID, "message").get_attribute("class")


def test_order_rejected_without_customer_name(driver, base_url):
    message = place_order(driver, base_url, "USB-C Hub", 1, "")
    assert "Order failed" in message
