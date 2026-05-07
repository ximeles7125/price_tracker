"""
Парсер Wildberries через Selenium с улучшенной эмуляцией браузера.
"""

import logging
import re
import time
import random
import shutil
import os
from typing import Optional, Tuple
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

logger = logging.getLogger(__name__)

# === Реалистичные User-Agent (ротация) ===
USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0',
]


def _get_random_user_agent() -> str:
    return random.choice(USER_AGENTS)


def _extract_price(text: str) -> Optional[float]:
    """
    Извлекает цену из строки, поддерживает форматы WB.

    Поддерживает:
    • "1 299 ₽" → 1299.0
    • "1 299,99 ₽" → 1299.99
    • "1,299.50" → 1299.5
    • "1299" → 1299.0
    • "7 097 ₽\n7 242 ₽" → 7097.0 (берёт первую)
    • "1\xa0000 ₽" → 1000.0 (неразрывный пробел)
    """
    if not text:
        return None
    try:
        text = str(text).strip()

        # Обработка множественных цен (берём первую)
        if '\n' in text:
            text = text.split('\n')[0].strip()

        # Нормализуем пробелы (включая неразрывные)
        text = re.sub(r'[\s\u00a0\u202f\u2009]+', ' ', text)

        # Удаляем всё кроме цифр, точки и запятой
        cleaned = re.sub(r'[^\d.,]', '', text.replace(',', '.'))

        if cleaned:
            price = float(cleaned)
            # Проверка на разумный диапазон
            if 0 < price < 10_000_000:
                return price
    except (ValueError, TypeError):
        pass
    return None


def _human_delay(min_sec: float = 2.0, max_sec: float = 5.0):
    """Человекоподобная задержка с небольшим джиттером."""
    base = random.uniform(min_sec, max_sec)
    jitter = random.uniform(-0.3, 0.3)
    time.sleep(max(0.5, base + jitter))


def _get_chrome_options(headless: bool = True) -> Options:
    """
    Настройки Chrome с явным путём к браузеру (для snap/системных установок).
    """
    options = Options()
    if headless:
        options.add_argument('--headless=new')
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--disable-gpu')
    options.add_argument('--window-size=1920,1080')
    options.add_argument('--disable-blink-features=AutomationControlled')
    options.add_experimental_option('excludeSwitches', ['enable-automation'])
    options.add_experimental_option('useAutomationExtension', False)
    options.add_argument(f'user-agent={_get_random_user_agent()}')

    # === БЛОКИРОВКА ИЗЛИШНИХ РЕСУРСОВ (ускоряет загрузку) ===
    options.add_argument('--disable-images')  # Не грузить картинки
    options.add_argument('--disable-javascript')  # Не выполнять сложный JS
    options.add_argument('--disable-gpu')  # Отключить GPU-ускорение
    options.add_argument('--disable-extensions')  # Отключить расширения
    options.add_argument('--disable-software-rasterizer')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--no-sandbox')

    # === БЛОКИРОВКА РЕКЛАМЫ И ТРЕКЕРОВ ===
    options.add_experimental_option('prefs', {
        'profile.default_content_setting_values': {
            'images': 2,  # 2 = block images
            'javascript': 1,  # 1 = allow (нужен для цены)
            'css': 1,  # 1 = allow (нужен для рендеринга)
        }
    })

    # === Явный путь к браузеру (для snap Chromium) ===
    chrome_paths = [
        '/snap/chromium/current/usr/lib/chromium-browser/chrome',  # snap (Linux)
        '/usr/bin/chromium',
        '/usr/bin/chromium-browser',
        '/usr/bin/google-chrome',
        '/usr/bin/google-chrome-stable',
        '/opt/google/chrome/chrome',
    ]

    for path in chrome_paths:
        if os.path.exists(path):
            options.binary_location = path
            logger.info(f"🔧 Используем Chrome: {path}")
            break
    else:
        # Фоллбэк: ищем через which
        chrome_bin = shutil.which('chromium') or shutil.which('chromium-browser') or shutil.which('google-chrome')
        if chrome_bin:
            options.binary_location = chrome_bin
            logger.info(f"🔧 Используем Chrome (через which): {chrome_bin}")

    return options


def _get_price_via_selenium(
        url: str,
        timeout: int = 40,
        headless: bool = False
) -> Tuple[Optional[float], Optional[str]]:
    """
    Упрощённый Selenium только для цены и названия (фоллбэк).

    Returns:
        tuple: (price: float|None, name: str|None)
    """
    logger.info(f"🕷️ Selenium (fallback): парсинг {url}")

    driver = None
    price, name = None, None

    try:
        # === 1. Человекоподобная задержка перед запуском ===
        _human_delay(0.3, 0.8)

        # === 2. Настройки Chrome ===
        options = _get_chrome_options(headless=headless)

        # === 3. Явный путь к chromedriver ===
        driver_path = shutil.which('chromedriver') or '/usr/bin/chromedriver'
        service = Service(executable_path=driver_path)

        driver = webdriver.Chrome(service=service, options=options)

        # === 4. Скрытие признаков автоматизации ===
        driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        driver.execute_script("Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3]})")
        driver.execute_script(
            "Object.defineProperty(navigator, 'languages', {get: () => ['ru-RU', 'ru', 'en-US', 'en']})")

        # === 5. Загрузка страницы ===
        _human_delay(0.2, 0.4)
        driver.get(url)

        # === 6. Ожидание рендеринга контента (ОПТИМИЗИРОВАНО) ===
        # Короткая задержка для начала рендеринга
        _human_delay(0.5, 1.0)

        # Один быстрый скролл для триггера ленивой загрузки
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight / 2);")
        _human_delay(0.5, 1.0)

        # Возврат наверх и финальная короткая пауза
        driver.execute_script("window.scrollTo(0, 0);")
        _human_delay(0.3, 0.8)

        wait = WebDriverWait(driver, timeout)

        # === 7. Извлечение цены ===
        price_selectors = [
            (By.XPATH, '//span[contains(@class, "priceBlockPrice")]//h2'),
            (By.XPATH, '//span[contains(@class, "priceBlockPrice")]'),
            (By.CSS_SELECTOR, 'span[class*="priceBlockPrice"]'),
            (By.CSS_SELECTOR, '[class*="productPrice"] [class*="price"]'),
            (By.CSS_SELECTOR, '.productSummary [class*="price"]'),
            (By.CSS_SELECTOR, 'span[data-price="current"]'),
            (By.XPATH, '//meta[@itemprop="price"]'),
        ]

        for by, selector in price_selectors:
            try:
                elements = wait.until(
                    EC.presence_of_all_elements_located((by, selector)),
                    message=f"Timeout для {selector}"
                )

                for el in elements:
                    if el.tag_name == 'meta':
                        text = el.get_attribute('content') or ''
                    else:
                        text = el.text.strip()

                    if text and re.search(r'\d', text):
                        if '\n' in text:
                            text = text.split('\n')[0].strip()
                        price = _extract_price(text)
                        if price:
                            logger.info(f"✅ Цена найдена: {price} ₽ (селектор: {selector})")
                            break
                if price:
                    break
            except Exception as e:
                logger.debug(f"⚠️ Селектор цены {selector} не сработал: {type(e).__name__}")
                continue

        # === 8. Извлечение названия (с фильтрацией сайта) ===
        if not name:
            name_selectors = [
                # ✅ НОВЫЕ: Конкретные селекторы Wildberries для названия товара
                (By.CSS_SELECTOR, 'h2[class*="productTitle"]'),  # ← КЛЮЧЕВОЙ!
                (By.CSS_SELECTOR, 'h1.BreadcrumbsProduct__name'),
                (By.CSS_SELECTOR, 'h1.product-page__title'),
                (By.CSS_SELECTOR, '[data-testid="product-name"]'),
                (By.CSS_SELECTOR, '.productPageHeader h1'),
                (By.CSS_SELECTOR, '.productHeader h1'),
                # ✅ Meta-теги — но с фильтрацией
                (By.XPATH, '//meta[@property="og:title"]'),
                (By.XPATH, '//meta[@name="title"]'),
            ]

            for by, selector in name_selectors:
                try:
                    element = wait.until(
                        EC.presence_of_element_located((by, selector)),
                        message=f"Timeout для {selector}"
                    )

                    if element.tag_name == 'meta':
                        raw_name = element.get_attribute('content') or ''
                    else:
                        raw_name = element.text.strip()

                    # ✅ ФИЛЬТРАЦИЯ: убираем название сайта
                    cleaned_name = _clean_product_name(raw_name)

                    if cleaned_name and 3 < len(cleaned_name) < 250:
                        name = cleaned_name
                        logger.info(f"✅ Название найдено: {name[:50]}... (селектор: {selector})")
                        break
                except Exception as e:
                    logger.debug(f"⚠️ Селектор названия {selector} не сработал: {type(e).__name__}")
                    continue

        # === 9. Фоллбэк: извлечение через JavaScript ===
        if price is None or not name:
            logger.debug("🔍 Фоллбэк: извлечение через JavaScript...")
            try:
                js_result = driver.execute_script("""
                    const result = { price: null, name: null };

                    // Поиск цены
                    const priceEls = document.querySelectorAll(
                        'span[class*="priceBlockPrice"], [class*="productPrice"] [class*="price"], [data-price]'
                    );
                    for (let el of priceEls) {
                        const text = el.textContent || el.getAttribute('content');
                        if (text && /\\d+[\\s.,]*\\d+/.test(text)) {
                            result.price = text.trim().split('\\n')[0];
                            break;
                        }
                    }

                    // Поиск названия — только конкретные селекторы
                    const nameEls = document.querySelectorAll(
                        'h1.BreadcrumbsProduct__name, h1.product-page__title, [data-testid="product-name"], .productPageHeader h1'
                    );
                    for (let el of nameEls) {
                        const text = el.textContent;
                        if (text && text.length > 3 && text.length < 250 && !/wildberries/i.test(text) && !/интернет-магазин/i.test(text)) {
                            result.name = text.trim();
                            break;
                        }
                    }

                    return result;
                """)

                if price is None and js_result.get('price'):
                    price = _extract_price(js_result['price'])
                    if price:
                        logger.info(f"✅ Цена найдена через JS: {price} ₽")

                if not name and js_result.get('name'):
                    cleaned = _clean_product_name(js_result['name'])
                    if cleaned and 3 < len(cleaned) < 250:
                        name = cleaned
                        logger.info(f"✅ Название найдено через JS: {name[:50]}...")

            except Exception as e:
                logger.debug(f"⚠️ JS-фоллбэк не сработал: {type(e).__name__}")

        logger.info(f"✅ Selenium fallback: цена={price}, название={name[:50] if name else None}...")
        return price, name

    except Exception as e:
        logger.error(f"❌ Selenium ошибка: {type(e).__name__}: {e}")
        import traceback
        logger.debug(traceback.format_exc())
        return None, None

    finally:
        if driver:
            try:
                driver.quit()
            except:
                pass


def _clean_product_name(raw_name: str) -> Optional[str]:
    """
    Очищает название товара от мусора: названия сайта, лишних символов.

    Примеры:
    • "Интернет-магазин : широкий ассортимент товаров" → None
    • "Wildberries - Шины летние 215 65 R16" → "Шины летние 215 65 R16"
    • "Шины летние 215/65 R16 Cf1100 XL 102H" → "Шины летние 215/65 R16 Cf1100 XL 102H"
    """
    if not raw_name:
        return None

    name = raw_name.strip()

    # === Список фраз, которые указывают на название сайта (НЕ товара) ===
    site_only_phrases = [
        'интернет-магазин', 'интернет магазин',
        'широкий ассортимент', 'ассортимент товаров',
        'товаров в интернет-магазине', 'в интернет-магазине',
        'бесплатная доставка', 'постоянные скидки',
        'купить в интернет-магазине', 'заказать с доставкой',
    ]

    # === Если строка содержит ТОЛЬКО маркеры сайта — отбрасываем ===
    name_lower = name.lower()
    if any(phrase in name_lower for phrase in site_only_phrases):
        # Проверяем, есть ли в строке что-то кроме маркеров сайта
        cleaned = name
        for phrase in site_only_phrases:
            cleaned = re.sub(re.escape(phrase), '', cleaned, flags=re.I)
        cleaned = re.sub(r'\s+[\|\-\:•]+\s+', ' ', cleaned)
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()

        # Если после очистки осталось что-то осмысленное — возвращаем
        if 3 < len(cleaned) < 250 and re.search(r'[\wа-яё/]', cleaned, re.I):
            return cleaned
        # Иначе — отбрасываем
        return None

    # === Разделители, по которым режем название ===
    separators = [' : ', ' | ', ' - ', ' — ', ' • ', ' :: ', ' // ']

    # === Разбиваем по разделителям и проверяем каждую часть ===
    parts = [name]
    for sep in separators:
        if sep in name:
            parts = name.split(sep)
            break

    # === Ищем часть, которая НЕ содержит маркеров сайта ===
    site_markers = [
        'wildberries', 'wb.ru', 'wildberries.ru',
        'интернет-магазин', 'интернет магазин',
        'купить', 'доставка', 'цена', 'отзывы',
        'распродажа', 'скидки', 'акции', 'онлайн',
    ]

    for part in parts:
        part = part.strip()
        part_lower = part.lower()

        # Если часть не содержит маркеров сайта и достаточно длинная — это название товара
        if not any(marker in part_lower for marker in site_markers):
            if 3 < len(part) < 250 and re.search(r'[\wа-яё/]', part, re.I):
                return re.sub(r'\s+', ' ', part).strip()

    # === Фоллбэк: берём первую часть, но очищаем от маркеров ===
    first_part = parts[0].strip()
    for marker in site_markers + site_only_phrases:
        first_part = re.sub(re.escape(marker), '', first_part, flags=re.I)
    first_part = re.sub(r'\s+[\|\-\:•]+\s+', ' ', first_part)
    first_part = re.sub(r'\s+', ' ', first_part).strip()

    if 3 < len(first_part) < 250 and re.search(r'[\wа-яё/]', first_part, re.I):
        return first_part

    return None


# NEW parse_wildberries
def parse_wildberries(url: str, timeout: int = 15, headless: bool = True,
                      use_api_first: bool = False) -> Tuple[Optional[float], Optional[str]]:

    # === ПРОВЕРКА КЭША ===
    from .wb_cache import get_from_cache, save_to_cache
    cached = get_from_cache(url)
    if cached:
        return cached
    """
    Оптимизированный парсинг с приоритетом API.

    Приоритет:
    1. Internal API (1-5 сек) ← БЫСТРО!
    2. Metadata API (1-5 сек) ← БЫСТРО!
    3. Selenium (30-60 сек) ← Только если API не сработали
    """
    logger.info(f"🔍 parse_wildberries вызван: {url}")

    price, name = None, None

    # === Попытка 1: Internal API (ПРИОРИТЕТ) ===
    if use_api_first:
        try:
            logger.info("🚀 Попытка 1: Internal API...")
            from .wb_internal_api import parse_wildberries_internal_api
            price, name = parse_wildberries_internal_api(url, timeout=10)

            if price is not None and name:
                logger.info(f"✅ Internal API успех: цена={price} ₽, название={name[:50]}...")
                return price, name
            else:
                logger.warning("⚠️ Internal API не вернул полных данных")
        except Exception as e:
            logger.warning(f"⚠️ Internal API ошибка: {type(e).__name__}: {e}")

    # === Попытка 2: Metadata API ===
    try:
        logger.info("🚀 Попытка 2: Metadata API...")
        from .wb_api import parse_wildberries_metadata_api
        name_meta, brand = parse_wildberries_metadata_api(url, timeout=10)

        if name_meta and not name:
            name = f"{brand} {name_meta}" if brand else name_meta
            logger.info(f"✅ Metadata API успех: название={name[:50]}...")
    except Exception as e:
        logger.warning(f"⚠️ Metadata API ошибка: {type(e).__name__}: {e}")

    # === Попытка 3: Selenium (только если API не сработали) ===
    if price is None or not name:
        logger.warning("⚠️ API не сработали, пробуем Selenium...")
        try:
            price_se, name_se = _get_price_via_selenium(url, timeout=30, headless=headless)

            if price_se and not price:
                price = price_se
            if name_se and not name:
                name = name_se

            if price or name:
                logger.info(f"✅ Selenium успех: цена={price} ₽, название={name[:50] if name else None}...")
        except Exception as e:
            logger.error(f"❌ Selenium ошибка: {type(e).__name__}: {e}")

    # === Fallback: заглушка ===
    if not name:
        nm_id = extract_nm_id(url)
        name = f"Товар Wildberries #{nm_id}" if nm_id else "Товар из бота"

    logger.info(f"✅ Итог: цена={price} ₽, название={name[:50]}...")

    # === СОХРАНЕНИЕ В КЭШ ===
    if price and name:
        save_to_cache(url, price, name)
    # ========================

    return price, name



def parse_wildberries_sync(url: str, **kwargs) -> Tuple[Optional[float], Optional[str]]:
    """Синхронная обёртка для Celery."""
    return parse_wildberries(url, **kwargs)