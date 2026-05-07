import asyncio
import httpx


async def get_wb_data(article):
    # Тот самый URL, который мы нашли в Network
    url = f"https://wb.ru{article}"

    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36'
    }

    async with httpx.AsyncClient(headers=headers) as client:
        response = await client.get(url)

        if response.status_code == 200:
            data = response.json()

            try:
                product = data['data']['products'][0]
                name = product['name']
                # Берем цену из того места, которое ты нашел
                # Делим на 100, так как ВБ отдает в копейках
                price = product['sizes'][0]['price']['product'] / 100

                return name, price
            except (KeyError, IndexError):
                return "Ошибка: данные не найдены (проверь артикул)", None
        else:
            return f"Ошибка сервера: {response.status_code}", None


async def main():
    # Давай проверим на каком-нибудь артикуле (можешь вставить свой)
    test_article = "211690181"
    print(f"Парсим артикул: {test_article}...")

    name, price = await get_wb_data(test_article)

    if price:
        print(f"Название: {name}")
        print(f"Цена (с ВБ банком): {price} руб.")
    else:
        print(name)


if __name__ == "__main__":
    asyncio.run(main())
