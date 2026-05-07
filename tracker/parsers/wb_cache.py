"""Кэширование результатов парсинга для снижения нагрузки."""

import os, json, hashlib
from datetime import datetime, timedelta

CACHE_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    'data', 'wb_cache.json'
)
CACHE_TTL = 3600  # 1 час

def _get_cache_key(url: str) -> str:
    return hashlib.md5(url.encode()).hexdigest()

def get_from_cache(url: str):
    """Получить данные из кэша."""
    if not os.path.exists(CACHE_FILE):
        return None
    try:
        with open(CACHE_FILE, 'r', encoding='utf-8') as f:
            cache = json.load(f)
        entry = cache.get(_get_cache_key(url))
        if entry:
            cached_at = datetime.fromisoformat(entry['timestamp'])
            if datetime.now() - cached_at < timedelta(seconds=CACHE_TTL):
                logger.info(f"💾 Кэш: цена={entry['price']}, название={entry['name'][:30]}")
                return entry['price'], entry['name']
    except: pass
    return None

def save_to_cache(url: str, price, name):
    """Сохранить данные в кэш."""
    if price is None or not name: return
    try:
        os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
        cache = {}
        if os.path.exists(CACHE_FILE):
            with open(CACHE_FILE, 'r', encoding='utf-8') as f:
                cache = json.load(f)
        cache[_get_cache_key(url)] = {
            'price': price,
            'name': name,
            'timestamp': datetime.now().isoformat()
        }
        with open(CACHE_FILE, 'w', encoding='utf-8') as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
        logger.info(f"💾 Сохранено в кэш")
    except: pass