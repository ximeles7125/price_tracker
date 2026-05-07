#!/usr/bin/env python3
import os, sys, time, django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
sys.path.append('/home/alex/Documents/price_tracker')
django.setup()

from tracker.parsers.wb import parse_wildberries_sync

url = 'https://www.wildberries.ru/catalog/219708579/detail.aspx'

print(f'🔍 Тест скорости: {url}')
print('-' * 60)

start = time.time()
price, name = parse_wildberries_sync(url, timeout=15)
elapsed = time.time() - start

print('-' * 60)
print(f'⏱️ Время: {elapsed:.2f} сек')
print(f'💰 Цена: {price}')
print(f'🛍️ Название: {name[:50]}...')
print('-' * 60)

if elapsed < 10:
    print('🎉 Отлично! Быстрее 10 секунд!')
elif elapsed < 30:
    print('✅ Нормально! Меньше 30 секунд!')
else:
    print('⚠️ Медленно! Проверь настройки API!')