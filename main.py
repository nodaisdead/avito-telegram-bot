from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
import requests
from bs4 import BeautifulSoup
import logging
import hashlib
from datetime import datetime
import time
import random
import json
import os

# Настройка для Railway
if 'RAILWAY_STATIC_URL' in os.environ or 'RAILWAY_ENVIRONMENT' in os.environ:
    REQUEST_DELAY = 5
    print("🚂 Запуск на Railway")
else:
    REQUEST_DELAY = 3
    print("💻 Локальный запуск")

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Файлы для сохранения данных
USER_DATA_FILE = "user_data.json"
TRACKED_SEARCHES_FILE = "tracked_searches.json"
SEEN_ADS_FILE = "seen_ads.json"

def load_data(filename):
    """Загружает данные из файла"""
    try:
        if os.path.exists(filename):
            with open(filename, 'r', encoding='utf-8') as f:
                return json.load(f)
    except Exception as e:
        logger.error(f"Ошибка загрузки {filename}: {e}")
    return {}

def save_data(filename, data):
    """Сохраняет данные в файл"""
    try:
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Ошибка сохранения {filename}: {e}")

# Загружаем данные при старте
user_search_data = load_data(USER_DATA_FILE)
tracked_searches = load_data(TRACKED_SEARCHES_FILE)
seen_ads_data = load_data(SEEN_ADS_FILE)
seen_ads = set(seen_ads_data.get('hashes', []))

last_request_time = 0

def get_random_headers():
    """Возвращает случайные заголовки чтобы обойти защиту"""
    user_agents = [
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36',
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/121.0',
    ]
    
    return {
        'User-Agent': random.choice(user_agents),
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
        'Accept-Language': 'ru-RU,ru;q=0.9,en;q=0.8',
    }

def safe_request(url, headers):
    """Безопасный запрос с задержкой"""
    global last_request_time
    
    current_time = time.time()
    time_since_last = current_time - last_request_time
    if time_since_last < REQUEST_DELAY:
        sleep_time = REQUEST_DELAY - time_since_last
        time.sleep(sleep_time)
    
    last_request_time = time.time()
    
    try:
        response = requests.get(url, headers=headers, timeout=15)
        return response
    except Exception as e:
        logger.error(f"Ошибка запроса: {e}")
        return None

def get_ad_hash(ad_data):
    ad_string = f"{ad_data['title']}_{ad_data['price']}_{ad_data['link']}"
    return hashlib.md5(ad_string.encode()).hexdigest()

def parse_avito(search_query, page=1):
    """Улучшенная функция парсинга с защитой от бана"""
    encoded_query = requests.utils.quote(search_query)
    url = f"https://www.avito.ru/rossiya?q={encoded_query}&p={page}"

    headers = get_random_headers()
    
    logger.info(f"🔍 Поиск: '{search_query}' (страница {page})")

    try:
        response = safe_request(url, headers)
        
        if response is None:
            return "Ошибка сети при запросе к Avito"
        
        if response.status_code == 429:
            logger.warning("⚠️ Avito заблокировал запрос (429)")
            return "Avito временно заблокировал запросы. Пожалуйста, подождите 5-10 минут."
        
        if response.status_code != 200:
            return f"Ошибка: не удалось загрузить страницу. Код ошибки: {response.status_code}"
        
        soup = BeautifulSoup(response.text, 'html.parser')
        items = soup.find_all('div', {'data-marker': 'item'})

        if not items:
            return "Объявления не найдены."

        results = []

        for item in items:
            title_elem = item.find('h3', {'itemprop': 'name'})
            title = title_elem.text.strip() if title_elem else 'Нет названия'

            price_elem = item.find('meta', {'itemprop': 'price'})
            if not price_elem:
                price_elem = item.find('span', {'itemprop': 'price'})
            price = price_elem.get('content') if price_elem else 'Цена не указана'

            link_elem = item.find('a', {'data-marker': 'item-title'})
            if link_elem:
                href = link_elem.get('href', '')
                if href and not href.startswith('http'):
                    link = 'https://www.avito.ru' + href.split('?')[0]
                else:
                    link = href.split('?')[0] if href else 'Ссылка не найдена'
            else:
                link = 'Ссылка не найдена'

            location_elem = item.find('div', {'data-marker': 'item-address'})
            location = location_elem.text.strip() if location_elem else 'Местоположение не указано'

            date_elem = item.find('div', {'data-marker': 'item-date'})
            date = date_elem.text.strip() if date_elem else 'Дата не указана'

            ad_data = {
                'title': title,
                'price': price,
                'link': link,
                'location': location,
                'date': date
            }
            
            results.append(ad_data)

        logger.info(f"✅ Найдено {len(results)} объявлений")
        return results
        
    except Exception as e:
        logger.error(f"❌ Ошибка парсинга: {e}")
        return f"Произошла ошибка при парсинге: {str(e)}"

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🤖 **Avito Parser Bot**\n\n"
        "🔍 **Как использовать:**\n"
        "• Просто напиши что ищешь\n"
        "• Используй команды для отслеживания\n\n"
        "📋 **Команды:**\n"
        "/track [запрос] - начать отслеживание\n"
        "/check - проверить новые объявления\n"
        "/mytracks - мои отслеживания\n"
        "/stoptrack [запрос] - остановить отслеживание\n"
        "/stoptrackall - остановить всё\n"
        "/help - показать справку\n\n"
        "🛡️ **Важно:** Делайте паузы между запросами!"
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start(update, context)

async def track_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    
    if not context.args:
        await update.message.reply_text("Укажите запрос для отслеживания.\nПример: /track кеды nike")
        return
    
    search_query = ' '.join(context.args)
    
    if user_id not in tracked_searches:
        tracked_searches[user_id] = {}
    
    if search_query in tracked_searches[user_id]:
        await update.message.reply_text(f"❌ Запрос '{search_query}' уже отслеживается.")
        return
    
    await update.message.chat.send_action(action="typing")
    
    results = parse_avito(search_query, page=1)
    
    if isinstance(results, str) and "заблокировал" in results:
        await update.message.reply_text(
            f"🛡️ {results}\n"
            "Подождите 10 минут и попробуйте снова."
        )
        return
    elif isinstance(results, str):
        await update.message.reply_text(f"❌ Ошибка: {results}")
        return
    
    tracked_searches[user_id][search_query] = {
        'seen_hashes': set(),
        'created_at': datetime.now().isoformat()
    }
    
    for ad in results[:10]:
        ad_hash = get_ad_hash(ad)
        tracked_searches[user_id][search_query]['seen_hashes'].add(ad_hash)
        seen_ads.add(ad_hash)
    
    await update.message.reply_text(
        f"✅ **Начал отслеживание:** '{search_query}'\n\n"
        f"📊 Найдено объявлений: {len(results)}\n"
        f"🔔 Используй /check для проверки новых\n"
        f"❌ Остановить: /stoptrack {search_query}"
    )

async def check_new_ads_manual(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ручная проверка новых объявлений"""
    user_id = update.message.from_user.id
    
    if user_id not in tracked_searches:
        await update.message.reply_text("📭 У вас нет активных отслеживаний.")
        return
    
    await update.message.chat.send_action(action="typing")
    
    new_ads_found = False
    
    for search_query, search_data in tracked_searches[user_id].items():
        results = parse_avito(search_query, page=1)
        
        if isinstance(results, str) and "заблокировал" in results:
            await update.message.reply_text(
                f"🛡️ {results}\n"
                "Проверка приостановлена."
            )
            return
        
        if isinstance(results, list) and results:
            new_ads = []
            
            for ad in results[:5]:
                ad_hash = get_ad_hash(ad)
                
                if (ad_hash not in seen_ads and 
                    ad_hash not in search_data['seen_hashes']):
                    
                    new_ads.append(ad)
                    search_data['seen_hashes'].add(ad_hash)
                    seen_ads.add(ad_hash)
            
            if new_ads:
                new_ads_found = True
                message = f"🆕 **Новые объявления:** '{search_query}'\n\n"
                
                for i, ad in enumerate(new_ads, 1):
                    message += f"{i}. **{ad['title']}**\n"
                    message += f"   💰 {ad['price']} руб\n"
                    message += f"   📍 {ad['location']}\n"
                    message += f"   📅 {ad['date']}\n"
                    message += f"   🔗 {ad['link']}\n\n"
                
                await update.message.reply_text(message)
    
    if not new_ads_found:
        await update.message.reply_text("📭 Новых объявлений не найдено.")

async def stoptrack_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    
    if not context.args:
        await update.message.reply_text("Укажите запрос для остановки.\nПример: /stoptrack кеды nike")
        return
    
    search_query = ' '.join(context.args)
    
    if (user_id in tracked_searches and 
        search_query in tracked_searches[user_id]):
        
        del tracked_searches[user_id][search_query]
        if not tracked_searches[user_id]:
            del tracked_searches[user_id]
        
        await update.message.reply_text(f"❌ Прекратил отслеживание: '{search_query}'")
    else:
        await update.message.reply_text(f"❌ Запрос '{search_query}' не найден.")

async def stoptrackall_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    
    if user_id in tracked_searches:
        count = len(tracked_searches[user_id])
        del tracked_searches[user_id]
        await update.message.reply_text(f"❌ Прекратил все отслеживания ({count} запросов)")
    else:
        await update.message.reply_text("📭 У вас нет активных отслеживаний.")

async def mytracks_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    
    if user_id not in tracked_searches or not tracked_searches[user_id]:
        await update.message.reply_text("📭 У вас нет активных отслеживаний.")
        return
    
    message = "📋 **Ваши отслеживаемые запросы:**\n\n"
    for i, search_query in enumerate(tracked_searches[user_id].keys(), 1):
        message += f"{i}. {search_query}\n"
    
    message += f"\n📊 Всего: {len(tracked_searches[user_id])} запросов\n"
    message += "🔔 Используйте /check для проверки новых объявлений"
    
    await update.message.reply_text(message)

async def more_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    
    if user_id not in user_search_data:
        await update.message.reply_text("❌ Сначала выполните поиск.")
        return
    
    search_data = user_search_data[user_id]
    current_page = search_data['page']
    search_query = search_data['query']
    
    next_page = current_page + 1
    
    await update.message.chat.send_action(action="typing")
    
    results = parse_avito(search_query, next_page)
    
    if isinstance(results, str) and "заблокировал" in results:
        await update.message.reply_text(
            f"🛡️ {results}\n"
            "Пагинация временно недоступна."
        )
        return
    elif isinstance(results, str):
        await update.message.reply_text(results)
    elif not results:
        await update.message.reply_text("📭 Больше объявлений не найдено.")
        del user_search_data[user_id]
    else:
        user_search_data[user_id]['page'] = next_page
        
        message = f"🔍 **Результаты:** '{search_query}' (Страница {next_page})\n\n"
        
        for i, item in enumerate(results, 1):
            message += f"{i}. **{item['title']}**\n"
            message += f"   💰 {item['price']} руб\n"
            message += f"   📍 {item['location']}\n"
            message += f"   🔗 {item['link']}\n\n"
        
        if len(message) > 4096:
            for x in range(0, len(message), 4096):
                await update.message.reply_text(message[x:x+4096])
        else:
            await update.message.reply_text(message)

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_message = update.message.text.lower().strip()
    user_id = update.message.from_user.id
    
    if user_message in ['еще', 'more', 'дальше', 'next']:
        await more_command(update, context)
        return
    
    # Проверка частых запросов
    if user_id in user_search_data:
        last_search_time = user_search_data[user_id].get('last_search', 0)
        time_since_last = time.time() - last_search_time
        if time_since_last < 5:
            await update.message.reply_text("⏳ Слишком частые запросы! Подождите 5 секунд...")
            return
    
    await update.message.chat.send_action(action="typing")
    
    if user_id not in user_search_data:
        user_search_data[user_id] = {}
    user_search_data[user_id]['last_search'] = time.time()
    
    results = parse_avito(user_message, page=1)
    
    if isinstance(results, str) and "заблокировал" in results:
        await update.message.reply_text(
            f"🛡️ {results}\n\n"
            "💡 **Рекомендации:**\n"
            "• Подождите 10 минут\n" 
            "• Используйте /track для автоматического отслеживания\n"
            "• Делайте паузы между запросами"
        )
    elif isinstance(results, str):
        await update.message.reply_text(results)
    elif not results:
        await update.message.reply_text("📭 По вашему запросу ничего не найдено.")
    else:
        user_search_data[user_id].update({
            'query': user_message,
            'page': 1
        })
        
        message = f"🔍 **Результаты по запросу:** '{user_message}'\n\n"
        
        for i, item in enumerate(results[:5], 1):
            message += f"{i}. **{item['title']}**\n"
            message += f"   💰 {item['price']} руб\n"
            message += f"   📍 {item['location']}\n"
            message += f"   🔗 {item['link']}\n\n"
        
        message += "💡 Используйте /track для автоматического отслеживания"
        
        await update.message.reply_text(message)

async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.error(f"Ошибка: {context.error}")
    if update and update.message:
        await update.message.reply_text("❌ Произошла ошибка. Пожалуйста, попробуйте позже.")

def main():
    # Получаем токен из переменных окружения Railway
    TOKEN = os.environ.get("TELEGRAM_TOKEN")
    
    if not TOKEN:
        print("❌ Ошибка: TELEGRAM_TOKEN не установлен")
        print("💡 Установите переменную TELEGRAM_TOKEN в настройках Railway")
        return

    # Создаем приложение
    application = Application.builder().token(TOKEN).build()
    
    # Добавляем обработчики
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("more", more_command))
    application.add_handler(CommandHandler("track", track_command))
    application.add_handler(CommandHandler("check", check_new_ads_manual))
    application.add_handler(CommandHandler("stoptrack", stoptrack_command))
    application.add_handler(CommandHandler("stoptrackall", stoptrackall_command))
    application.add_handler(CommandHandler("mytracks", mytracks_command))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    application.add_error_handler(error_handler)

    print("🚂 Бот запущен на Railway!")
    print("🤖 Бот готов к работе!")
    print("📱 Напишите /start вашему боту в Telegram")
    
    try:
        application.run_polling()
    except KeyboardInterrupt:
        print("\n🛑 Остановка бота...")
    except Exception as e:
        print(f"❌ Критическая ошибка: {e}")
    finally:
        print("💾 Сохраняем данные...")
        save_data(USER_DATA_FILE, user_search_data)
        save_data(TRACKED_SEARCHES_FILE, tracked_searches)
        save_data(SEEN_ADS_FILE, {'hashes': list(seen_ads)})
        print("✅ Данные сохранены")

if __name__ == '__main__':
    main()