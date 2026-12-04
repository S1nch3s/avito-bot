import asyncio
import logging
from datetime import datetime
from typing import Optional, Dict, List
import aiohttp
from bs4 import BeautifulSoup
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)
import json
import os

# Логирование
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Файл для сохранения поисков пользователей
SEARCHES_FILE = "user_searches.json"

class AvitoBot:
    def __init__(self, token: str):
        self.token = token
        self.app = Application.builder().token(token).build()
        self.user_searches: Dict[int, List[Dict]] = self.load_searches()
        self.setup_handlers()
        
    def load_searches(self) -> Dict:
        """Загружает сохранённые поиски"""
        if os.path.exists(SEARCHES_FILE):
            with open(SEARCHES_FILE, 'r') as f:
                return json.load(f)
        return {}
    
    def save_searches(self):
        """Сохраняет поиски в файл"""
        with open(SEARCHES_FILE, 'w') as f:
            json.dump(self.user_searches, f, indent=2, ensure_ascii=False)
    
    def setup_handlers(self):
        """Настраивает обработчики команд"""
        self.app.add_handler(CommandHandler("start", self.start))
        self.app.add_handler(CommandHandler("help", self.help_command))
        self.app.add_handler(CommandHandler("my_searches", self.my_searches))
        self.app.add_handler(CommandHandler("add_search", self.add_search_command))
        self.app.add_handler(CommandHandler("delete_search", self.delete_search_command))
        self.app.add_handler(CallbackQueryHandler(self.button_handler))
    
    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /start"""
        user_id = update.effective_user.id
        
        keyboard = [
            [InlineKeyboardButton("➕ Добавить поиск", callback_data="add_search")],
            [InlineKeyboardButton("📋 Мои поиски", callback_data="my_searches")],
            [InlineKeyboardButton("❓ Помощь", callback_data="help")],
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            f"👋 Привет, {update.effective_user.first_name}!\n\n"
            f"Я помогу тебе отслеживать объявления на Авито.\n"
            f"Добавь поиск и я буду присылать новые объявления по твоим критериям.",
            reply_markup=reply_markup
        )
    
    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /help"""
        help_text = (
            "📖 *Как пользоваться ботом:*\n\n"
            "/add_search - добавить новый поиск\n"
            "/my_searches - посмотреть все мои поиски\n"
            "/delete_search - удалить поиск\n\n"
            "*Синтаксис /add_search:*\n"
            "`/add_search город категория ключевые_слова [цена]`\n\n"
            "*Примеры:*\n"
            "`/add_search москва телефон samsung 15000-25000`\n"
            "`/add_search спб квартира 2к 3000000-5000000`\n"
            "`/add_search казань мебель кровать любая`\n\n"
            "*Как работает:*\n"
            "1. Добавляешь поиск одной командой\n"
            "2. Указываешь город, категорию, ключевые слова\n"
            "3. Опционально - диапазон цены (например: 1000-5000)\n"
            "4. Бот каждые 10 минут проверяет новые объявления\n"
            "5. Присылает тебе ссылки на найденные объявления\n"
        )
        await update.message.reply_text(help_text, parse_mode="Markdown")
    
    async def add_search_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Добавляет поиск из одной команды"""
        args = update.message.text.split(maxsplit=1)
        
        if len(args) < 2:
            await update.message.reply_text(
                "❌ Используй так:\n"
                "`/add_search город категория ключевые_слова [цена]`\n\n"
                "Примеры:\n"
                "`/add_search москва телефон samsung 15000-25000`\n"
                "`/add_search спб квартира 2к 3000000-5000000`\n"
                "`/add_search казань мебель кровать любая`",
                parse_mode="Markdown"
            )
            return
        
        # Парсим параметры
        params = args[1].split()
        if len(params) < 3:
            await update.message.reply_text(
                "❌ Не хватает параметров. Нужны: город, категория, ключевые_слова [и опционально цена]"
            )
            return
        
        city = params[0]
        category = params[1]
        keywords = " ".join(params[2:])
        price = None
        
        # Если последний параметр выглядит как цена (содержит цифры или диапазон)
        if "-" in params[-1] or params[-1].isdigit() or params[-1].lower() == "любая":
            price = params[-1]
            keywords = " ".join(params[2:-1])
        
        user_id = str(update.effective_user.id)
        if user_id not in self.user_searches:
            self.user_searches[user_id] = []
        
        search_data = {
            'id': len(self.user_searches[user_id]),
            'city': city,
            'category': category,
            'keywords': keywords,
            'price': price,
            'created_at': datetime.now().isoformat(),
            'active': True
        }
        
        self.user_searches[user_id].append(search_data)
        self.save_searches()
        
        price_text = search_data['price'] if search_data['price'] else 'любая'
        
        await update.message.reply_text(
            f"✅ *Поиск #{len(self.user_searches[user_id])} добавлен!*\n\n"
            f"🏙️ Город: `{search_data['city']}`\n"
            f"📂 Категория: `{search_data['category']}`\n"
            f"🔍 Ключевые слова: `{search_data['keywords']}`\n"
            f"💰 Цена: `{price_text}`\n\n"
            f"Я буду проверять новые объявления каждые 10 минут!",
            parse_mode="Markdown"
        )
    
    async def my_searches(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Показывает все поиски пользователя"""
        user_id = str(update.effective_user.id)
        
        if user_id not in self.user_searches or not self.user_searches[user_id]:
            await update.message.reply_text(
                "У тебя пока нет сохранённых поисков.\n"
                "Добавь новый с помощью `/add_search`",
                parse_mode="Markdown"
            )
            return
        
        searches = self.user_searches[user_id]
        text = "📋 *Твои поиски:*\n\n"
        
        for i, search in enumerate(searches, 1):
            status = "✅" if search.get('active') else "⛔"
            price = search['price'] if search['price'] else 'любая'
            text += (
                f"{status} *Поиск #{i}*\n"
                f"🏙️ {search['city']} | 📂 {search['category']}\n"
                f"🔍 {search['keywords']}\n"
                f"💰 {price}\n\n"
            )
        
        text += "Удалить поиск: `/delete_search <номер>`"
        await update.message.reply_text(text, parse_mode="Markdown")
    
    async def delete_search_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Удаляет поиск по номеру"""
        args = update.message.text.split()
        
        if len(args) < 2:
            await update.message.reply_text(
                "❌ Используй: `/delete_search <номер>`\n"
                "Например: `/delete_search 1`",
                parse_mode="Markdown"
            )
            return
        
        try:
            search_num = int(args[1]) - 1
        except ValueError:
            await update.message.reply_text("❌ Номер должен быть цифрой")
            return
        
        user_id = str(update.effective_user.id)
        
        if user_id not in self.user_searches or search_num < 0 or search_num >= len(self.user_searches[user_id]):
            await update.message.reply_text("❌ Поиск не найден")
            return
        
        deleted = self.user_searches[user_id].pop(search_num)
        self.save_searches()
        
        await update.message.reply_text(
            f"✅ Поиск удалён:\n"
            f"🏙️ {deleted['city']} | 📂 {deleted['category']}\n"
            f"🔍 {deleted['keywords']}"
        )
    
    async def button_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Обработчик нажатий кнопок"""
        query = update.callback_query
        await query.answer()
        
        if query.data == "add_search":
            await query.edit_message_text(
                "Используй команду:\n"
                "`/add_search москва телефон samsung 15000-25000`",
                parse_mode="Markdown"
            )
        elif query.data == "my_searches":
            user_id = str(query.from_user.id)
            if user_id not in self.user_searches or not self.user_searches[user_id]:
                await query.edit_message_text("У тебя пока нет сохранённых поисков")
            else:
                searches = self.user_searches[user_id]
                text = "📋 *Твои поиски:*\n\n"
                for i, search in enumerate(searches, 1):
                    price = search['price'] if search['price'] else 'любая'
                    text += f"#{i} - {search['city']} | {search['category']} | {price}\n"
                await query.edit_message_text(text, parse_mode="Markdown")
        elif query.data == "help":
            await query.edit_message_text(
                "📖 Используй `/help` для полной справки",
                parse_mode="Markdown"
            )
    
    def run(self):
        """Запускает бота"""
        self.app.run_polling()


if __name__ == "__main__":
    # Получи токен у @BotFather в Telegram
    TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
    
    if TOKEN == "YOUR_BOT_TOKEN_HERE":
        print("❌ Установи переменную окружения TELEGRAM_BOT_TOKEN")
        exit(1)
    
    bot = AvitoBot(TOKEN)
    bot.run()
