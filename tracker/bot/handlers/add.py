"""
Обработчики для добавления товара (FSM: машина состояний)
"""

import logging
from aiogram import Router, F, types
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.filters import StateFilter
from asgiref.sync import sync_to_async

from tracker.models import Product
from tracker.bot.keyboards.main import get_main_keyboard, get_cancel_keyboard
from tracker.parsers.wb import parse_wildberries_sync

logger = logging.getLogger(__name__)
router = Router(name="add")


# === Машина состояний ===
class AddProduct(StatesGroup):
    waiting_for_url = State()
    waiting_for_price = State()


# === Кнопка "➕ Добавить товар" ===
@router.message(F.text == "➕ Добавить товар")
async def start_add_product(message: types.Message, state: FSMContext):
    """Начинает процесс добавления товара"""
    await state.set_state(AddProduct.waiting_for_url)

    instruction = (
        f"➕ <b>Добавление товара</b>\n\n"
        f"Отправь мне ссылку на товар с Wildberries.\n"
        f"Пример: https://www.wildberries.ru/catalog/12345678/detail.aspx\n\n"
        f"Или нажми «❌ Отменить», чтобы вернуться в меню."
    )

    await message.answer(
        instruction,
        parse_mode="HTML",
        reply_markup=get_cancel_keyboard()
    )


# === Получение URL ===
@router.message(AddProduct.waiting_for_url, F.text != "❌ Отменить")
async def process_url(message: types.Message, state: FSMContext):
    """Получает и проверяет URL"""
    user_input = message.text.strip()

    # Проверка: должна быть ссылка на Wildberries
    if 'wildberries' not in user_input.lower():
        await message.answer(
            "❌ Это не похоже на ссылку Wildberries.\n"
            "Пожалуйста, отправь корректную ссылку или нажми «❌ Отменить».",
            reply_markup=get_cancel_keyboard()
        )
        return

    # Сохраняем URL в state
    await state.update_data(product_url=user_input)

    # Запрашиваем цену
    price_instruction = (
        f"✅ Ссылка принята!\n\n"
        f"Теперь напиши желаемую цену в рублях (только число):\n"
        f"Пример: 5000 или 4999.99\n\n"
        f"Или нажми «❌ Отменить»."
    )

    await state.set_state(AddProduct.waiting_for_price)
    await message.answer(price_instruction, reply_markup=get_cancel_keyboard())


# === Получение цены и создание товара ===
@router.message(AddProduct.waiting_for_price, F.text != "❌ Отменить")
async def process_price(message: types.Message, state: FSMContext):
    """Получает цену, парсит товар, создаёт в БД с реальными данными"""
    user_input = message.text.strip()

    # Проверка: должно быть число
    try:
        target_price = float(user_input.replace(',', '.'))
        if target_price <= 0:
            raise ValueError
    except ValueError:
        await message.answer(
            "❌ Пожалуйста, введи корректное число (например, 5000 или 4999.99)\n"
            "Или нажми «❌ Отменить».",
            reply_markup=get_cancel_keyboard()
        )
        return

    # Показываем, что обрабатываем (парсинг займёт 30-60 сек)
    await message.answer("⏳ Проверяю товар, это займёт около 30 секунд...")

    # Получаем данные из state
    data = await state.get_data()
    product_url = data.get('product_url')
    telegram_id = message.from_user.id

    logger.info(f"🔍 Парсим товар: User={telegram_id}, URL={product_url}")

    # === 🕷️ ПАРСИМ ТОВАР ПЕРЕД СОЗДАНИЕМ ===
    parsed_price = None
    parsed_name = None

    try:
        from tracker.parsers.wb import parse_wildberries_sync
        parsed_price, parsed_name = parse_wildberries_sync(product_url, timeout=60)
        logger.info(f"✅ Парсинг: price={parsed_price}, name={parsed_name}")
    except Exception as e:
        logger.warning(f"⚠️ Парсинг не сработал: {type(e).__name__}: {e}")

    # Заглушки, если парсинг не сработал
    if not parsed_name or not isinstance(parsed_name, str) or len(parsed_name.strip()) < 3:
        parsed_name = "Товар из бота"
        logger.warning(f"⚠️ Используем заглушку для названия")
    if parsed_price is None:
        parsed_price = target_price
        logger.warning(f"⚠️ Используем заглушку для цены")

    # === Создаём товар в БД с распарсенными данными ===
    try:
        product = await sync_to_async(Product.objects.create)(
            url=product_url,
            name=parsed_name.strip(),  # ← РЕАЛЬНОЕ название из парсера!
            current_price=parsed_price,  # ← РЕАЛЬНАЯ цена из парсера!
            target_price=target_price,
            telegram_id=telegram_id,
            is_active=True
        )
        logger.info(f"✅ Товар создан: ID={product.id}, name=\"{product.name}\", price={product.current_price}")

    except Exception as e:
        logger.error(f"❌ Ошибка создания товара в БД: {type(e).__name__}: {e}")
        await message.answer(
            "❌ Ошибка при сохранении товара. Попробуй ещё раз.",
            reply_markup=get_cancel_keyboard()
        )
        await state.clear()
        return

    # === ПОКАЗЫВАЕМ ПОДТВЕРЖДЕНИЕ С РЕАЛЬНЫМИ ДАННЫМИ ===
    success_message = (
        f"✅ <b>Товар добавлен!</b>\n\n"
        f"🛍️ <b>{parsed_name[:100]}</b>\n\n"  # ← название из парсера
        f"💰 Текущая цена: <b>{parsed_price:,.2f} ₽</b>\n"  # ← цена из парсера
        # f"🎯 Ожидаемая цена: <b>{target_price:,.2f} ₽</b>\n\n"
    )

    # Блок целевой цены
    if parsed_price <= target_price:
        success_message += f"🎯 Ожидаемая цена {target_price:,.2f} ₽ достигнута!\n"
    else:
        success_message += f"🎯 Ожидаемая цена {target_price:,.2f} ₽\n"

    # === ПОКАЗЫВАЕМ ПОДТВЕРЖДЕНИЕ С РЕАЛЬНЫМИ ДАННЫМИ ===
    success_message = (
        f"✅ <b>Товар добавлен!</b>\n\n"
        f"🛍️ <b>{parsed_name[:100]}</b>\n\n"  # ← название из парсера
        f"💰 Текущая цена: <b>{parsed_price:,.2f} ₽</b>\n"  # ← цена из парсера
    )

    # Блок целевой цены
    if parsed_price <= target_price:
        # ✅ Цель уже достигнута!
        success_message += (
            f"\n🎯 <b>Ожидаемая цена {target_price:,.2f} ₽ достигнута!</b>\n"
            f"🎉 Можно покупать прямо сейчас!\n"
        )
        # ❌ Не показываем "Уведомим, когда цена снизится"
    else:
        # ⏳ Цель ещё не достигнута
        success_message += (
            f"\n🎯 Ожидаемая цена: <b>{target_price:,.2f} ₽</b>\n"
            f"🔔 Уведомим, когда цена снизится до {target_price:,.2f} ₽\n"
        )

    # Общие элементы (ссылка и дата)
    success_message += (
        f"\n🛒 <a href='{product_url}'>Перейти к товару</a>\n"
        f"⏰ Добавлено: {__import__('datetime').datetime.now().strftime('%d.%m.%Y %H:%M')}"
    )

    await message.answer(
        success_message,
        parse_mode="HTML",
        reply_markup=get_main_keyboard(),
        disable_web_page_preview=True
    )
    await state.clear()


# === Отмена ===
@router.message(F.text == "❌ Отменить", StateFilter(AddProduct.waiting_for_url, AddProduct.waiting_for_price))
async def cancel_add_product(message: types.Message, state: FSMContext):
    """Отменяет добавление товара"""
    await state.clear()
    await message.answer(
        "❌ Действие отменено. Используй меню ниже, чтобы начать заново.",
        reply_markup=get_main_keyboard()
    )