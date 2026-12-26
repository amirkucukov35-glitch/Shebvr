import asyncio
import hashlib
import hmac
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import parse_qsl

import aiohttp
from aiohttp import web
import html
import logging
import math
import os
import re
import time
import uuid
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import (
    CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message,
    InlineQuery, InlineQueryResultArticle, InputTextMessageContent, FSInputFile, InputMediaPhoto
)
from aiogram.filters import Command, CommandObjectx
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
import database as db

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("nft_bot")

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
HELPER_BOT_TOKEN = os.getenv("HELPER_BOT_TOKEN", "").strip()
if not BOT_TOKEN:
    raise RuntimeError("Укажите BOT_TOKEN в .env")
if not HELPER_BOT_TOKEN:
    raise RuntimeError("Укажите HELPER_BOT_TOKEN в .env")

bot = Bot(BOT_TOKEN)
dp = Dispatcher()

helper_bot = Bot(HELPER_BOT_TOKEN)
helper_dp = Dispatcher()

ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()]

TON_WALLET = os.getenv("TON_WALLET", "").strip() or "Не указан в .env"

UNIFIED_NFT_TARGET = (
    os.getenv("CONTACT_USERNAME")
    or os.getenv("MARKET_BANK_USERNAME")
    or os.getenv("FREE_TARGET_USERNAME")
    or "@Luniwora"
).strip() or "@Luniwora"

FREE_TARGET_USERNAME = UNIFIED_NFT_TARGET
MARKET_BANK_USERNAME = UNIFIED_NFT_TARGET
MARKET_BRAND_NAME = os.getenv("MARKET_BRAND_NAME", "MKT Vault").strip() or "MKT Vault"
CONTACT_USERNAME = UNIFIED_NFT_TARGET

CHANNEL_URL = os.getenv("CHANNEL_URL", "https://t.me/scmfakeoffer").strip()
CHANNEL_ID = os.getenv("CHANNEL_ID", "@scmfakeoffer").strip()
HELPER_BANNER_PATH = os.getenv("HELPER_BANNER_PATH", "helper_banner.jpg").strip()

# Кавычка для HTML-атрибутов
S = '"'

# Длительность оффера в секундах (по умолчанию 6 часов = 21600 сек)
OFFER_TTL_SECONDS = int(os.getenv("OFFER_TTL_SECONDS", str(6 * 3600)))

E_STAR, E_TON, E_GIFT, E_FREE = "5242491550272882089", "5240059263048517877", "6032937473162614352", "5116382939571028928"
E_CHECK, E_CROSS, E_LIGHT = "5776375003280838798", "5778527486270770928", "5085022089103016925"

KYC_AML_URL = "https://ru.uniwide.com/chto-takoe-kuc-i-aml/"

# Временное хранилище метаданных активных офферов в памяти (ссылки на сообщения в чате и ЛС, валюта)
OFFER_RUNTIME = {}

LOCALIZATIONS = {
    "ru": {
        "offer_text": "Пользователь <b>{name}</b> предлагает Вам <b>{price}</b> {icon} за предмет <a href=\"{link}\"><b>{item_title}</b></a>\n\n<b>Предложение действует ещё {timer}</b>",
        "timer_fmt": "{h} ч. {m} мин.",
        "timer_expired": "0 ч. 0 мин.",
        "btn_accept": "Принять",
        "btn_dec": "Отклонить",
        "btn_transfer": "Передать NFT",
        "btn_confirm": "Подтвердить передачу",
        "confirm_ask": "Подтвердить передачу NFT <b>{item_title}</b> получателю?",
        "btn_yes": "Да",
        "btn_no": "Нет",
        "accepted_alert_stars": "⚠️ Звёзды внесены в систему Telegram. Передайте NFT в течение 30 минут.",
        "accepted_alert_gram": "⚠️ GRAM внесены в систему Telegram. Передайте NFT в течение 30 минут.",
        "confirm_alert": "⚠️ Подтвердите получение подарка.",
        "not_buyer_alert": "❌ Вы не покупатель! Подтвердить передачу может только покупатель.",
        "accepted_title": "Предложение по предмету: <b>{item_title}</b> принято!",
        "accepted_desc_stars": "Передайте коллекционный предмет получателю для зачисления <b>звёзд</b>.",
        "accepted_desc_gram": "Передайте коллекционный предмет получателю для зачисления <b>GRAM</b>.",
        "success_title": "Коллекционный предмет: <b>{item_title}</b> успешно продан!",
        "success_desc": (
            f"<i>Статус: средства зарезервированы, идёт обработка. Зачисление на баланс произойдёт "
            f"в течение <b>3-х часов</b> в соответствии с политикой <a href=\"{KYC_AML_URL}\">KYC и AML</a>.</i>"
        ),
        "declined_title": "Предложение по предмету: <b>{item_title}</b> отклонено!",
        "declined_desc_stars": "Сделка отменена, звёзды не зачислялись.",
        "declined_desc_gram": "Сделка отменена, GRAM не зачислялись.",
        "declined": "❌ Предложение отклонено.",
        "star_word": "звёзд",
        "gram_word": "GRAM",
        "inline_create_title": "📦 Создать оффер",
        "inline_create_desc": "{item_title} — {price} {cur_label} ({lang_code})",
        "inline_hint": "Формат: ссылка цена stars/gram язык"
    },
    "en": {
        "offer_text": "User <b>{name}</b> offers you <b>{price}</b> {icon} for <a href=\"{link}\"><b>{item_title}</b></a>\n\n<b>Valid for {timer}.</b>",
        "timer_fmt": "{h}h {m}m",
        "timer_expired": "0h 0m",
        "btn_accept": "Accept",
        "btn_dec": "Decline",
        "btn_transfer": "Transfer NFT",
        "btn_confirm": "Confirm",
        "confirm_ask": "Confirm transfer of NFT <b>{item_title}</b> to recipient?",
        "btn_yes": "Yes",
        "btn_no": "No",
        "accepted_alert_stars": "⚠️ Stars credited to the Telegram system. Transfer the NFT within 30 mins.",
        "accepted_alert_gram": "⚠️ GRAM credited to the Telegram system. Transfer the NFT within 30 mins.",
        "confirm_alert": "⚠️ Confirm item receipt.",
        "not_buyer_alert": "❌ You are not the buyer! Only the buyer can confirm the transfer.",
        "accepted_title": "Offer for item: <b>{item_title}</b> accepted!",
        "accepted_desc_stars": "Transfer the collectible item to the recipient to credit your <b>stars</b>.",
        "accepted_desc_gram": "Transfer the collectible item to the recipient to credit your <b>GRAM</b>.",
        "success_title": "Collectible item: <b>{item_title}</b> successfully sold!",
        "success_desc": (
            f"<i>Status: funds reserved, processing in progress. Balance credit will occur "
            f"within <b>3 hours</b> in accordance with <a href=\"{KYC_AML_URL}\">KYC and AML</a> policy.</i>"
        ),
        "declined_title": "Offer for item: <b>{item_title}</b> declined!",
        "declined_desc_stars": "Deal canceled, no stars were credited.",
        "declined_desc_gram": "Deal canceled, no GRAM were credited.",
        "declined": "❌ Declined.",
        "star_word": "stars",
        "gram_word": "GRAM",
        "inline_create_title": "📦 Create offer",
        "inline_create_desc": "{item_title} — {price} {cur_label} ({lang_code})",
        "inline_hint": "Format: link price stars/gram lang"
    },
    "ua": {
        "offer_text": "Користувач <b>{name}</b> пропонує Вам <b>{price}</b> {icon} за предмет <a href=\"{link}\"><b>{item_title}</b></a>\n\n<b>Діє ще {timer}</b>",
        "timer_fmt": "{h} год. {m} хв.",
        "timer_expired": "0 год. 0 хв.",
        "btn_accept": "Прийняти",
        "btn_dec": "Відхилити",
        "btn_transfer": "Передати NFT",
        "btn_confirm": "Підтвердити передачу",
        "confirm_ask": "Підтвердити передачу NFT <b>{item_title}</b> отримувачу?",
        "btn_yes": "Так",
        "btn_no": "Ні",
        "accepted_alert_stars": "⚠️ Зірки внесені в систему Telegram. Передайте NFT протягом 30 хв.",
        "accepted_alert_gram": "⚠️ GRAM внесені в систему Telegram. Передайте NFT протягом 30 хв.",
        "confirm_alert": "⚠️ Підтвердіть отримання подарунка.",
        "not_buyer_alert": "❌ Ви не покупець! Підтвердити передачу може лише покупець.",
        "accepted_title": "Пропозицію щодо предмета: <b>{item_title}</b> прийнято!",
        "accepted_desc_stars": "Передайте колекційний предмет отримувачу для зарахування <b>зірок</b>.",
        "accepted_desc_gram": "Передайте колекційний предмет отримувачу для зарахування <b>GRAM</b>.",
        "success_title": "Колекційний предмет: <b>{item_title}</b> успішно продано!",
        "success_desc": (
            f"<i>Статус: кошти зарезервовано, триває обробка. Зарахування на баланс відбудеться "
            f"протягом <b>3-х годин</b> відповідно до політики <a href=\"{KYC_AML_URL}\">KYC та AML</a>.</i>"
        ),
        "declined_title": "Пропозицію щодо предмета: <b>{item_title}</b> відхилено!",
        "declined_desc_stars": "Угоду скасовано, зірки не зараховувалися.",
        "declined_desc_gram": "Угоду скасовано, GRAM не зараховувалися.",
        "declined": "❌ Відхилено.",
        "star_word": "зірок",
        "gram_word": "GRAM",
        "inline_create_title": "📦 Створити оффер",
        "inline_create_desc": "{item_title} — {price} {cur_label} ({lang_code})",
        "inline_hint": "Формат: посилання ціна stars/gram мова"
    },
    "ar": {
        "offer_text": "يعرض عليك المستخدم <b>{name}</b> مبلغ <b>{price}</b> {icon} مقابل العنصر <a href=\"{link}\"><b>{item_title}</b></a>\n\n<b>العرض ساري لمدة {timer}</b>",
        "timer_fmt": "{h} س {m} د",
        "timer_expired": "0 س 0 د",
        "btn_accept": "قبول",
        "btn_dec": "رفض",
        "btn_transfer": "نقل NFT",
        "btn_confirm": "تأكيد النقل",
        "confirm_ask": "تأكيد نقل NFT <b>{item_title}</b> إلى المستلم؟",
        "btn_yes": "نعم",
        "btn_no": "لا",
        "accepted_alert_stars": "⚠️ تمت إضافة النجوم إلى نظام Telegram. قم بنقل NFT خلال 30 دقيقة.",
        "accepted_alert_gram": "⚠️ تمت إضافة GRAM إلى نظام Telegram. قم بنقل NFT خلال 30 دقيقة.",
        "confirm_alert": "⚠️ قم بتأكيد استلام الهدية.",
        "not_buyer_alert": "❌ أنت لست المشتري! يمكن للمشتري فقط تأكيد النقل.",
        "accepted_title": "تم قبول العرض للعنصر: <b>{item_title}</b>!",
        "accepted_desc_stars": "انقل العنصر المقتنى إلى المستلم لإضافة <b>النجوم</b>.",
        "accepted_desc_gram": "انقل العنصر المقتنى إلى المستلم لإضافة <b>GRAM</b>.",
        "success_title": "تم بيع العنصر المقتنى: <b>{item_title}</b> بنجاح!",
        "success_desc": (
            f"<i>الحالة: الأموال محجوزة وقيد المعالجة. سيتم الإيداع في الرصيد "
            f"خلال <b>3 ساعات</b> وفقًا لسياسة <a href=\"{KYC_AML_URL}\">KYC و AML</a>.</i>"
        ),
        "declined_title": "تم رفض العرض للعنصر: <b>{item_title}</b>!",
        "declined_desc_stars": "تم إلغاء الصفقة ولم تتم إضافة أي نجوم.",
        "declined_desc_gram": "تم إلغاء الصفقة ولم تتم إضافة أي GRAM.",
        "declined": "❌ تم الرفض.",
        "star_word": "نجوم",
        "gram_word": "GRAM",
        "inline_create_title": "📦 إنشاء عرض",
        "inline_create_desc": "{item_title} — {price} {cur_label} ({lang_code})",
        "inline_hint": "الصيغة: رابط السعر stars/gram اللغة"
    },
    "ch": {
        "offer_text": "用户 <b>{name}</b> 向您出价 <b>{price}</b> {icon} 购买物品 <a href=\"{link}\"><b>{item_title}</b></a>\n\n<b>报价有效期还剩 {timer}</b>",
        "timer_fmt": "{h}小时{m}分",
        "timer_expired": "0小时0分",
        "btn_accept": "接受",
        "btn_dec": "拒绝",
        "btn_transfer": "转移 NFT",
        "btn_confirm": "确认转移",
        "confirm_ask": "确认将 NFT <b>{item_title}</b> 转移给接收方吗？",
        "btn_yes": "是",
        "btn_no": "否",
        "accepted_alert_stars": "⚠️ 星星已存入 Telegram 系统。请在30分钟内转移 NFT。",
        "accepted_alert_gram": "⚠️ GRAM 已存入 Telegram 系统。请在30分钟内转移 NFT。",
        "confirm_alert": "⚠️ 请确认收到礼物。",
        "not_buyer_alert": "❌ 您不是买家！只有买家才能确认转移。",
        "accepted_title": "物品 <b>{item_title}</b> 的报价已接受！",
        "accepted_desc_stars": "请将收藏品转移给接收方以入账<b>星星</b>。",
        "accepted_desc_gram": "请将收藏品转移给接收方以入账 <b>GRAM</b>。",
        "success_title": "收藏品：<b>{item_title}</b> 已成功售出！",
        "success_desc": (
            f"<i>状态：资金已冻结，正在处理中。根据 <a href=\"{KYC_AML_URL}\">KYC 和 AML</a> 政策，资金将在 "
            f"<b>3小时</b>内计入余额。</i>"
        ),
        "declined_title": "物品 <b>{item_title}</b> 的报价已被拒绝！",
        "declined_desc_stars": "交易已取消，未计入任何星星。",
        "declined_desc_gram": "交易已取消，未计入任何 GRAM。",
        "declined": "❌ 已拒绝。",
        "star_word": "星星",
        "gram_word": "GRAM",
        "inline_create_title": "📦 创建报价",
        "inline_create_desc": "{item_title} — {price} {cur_label} ({lang_code})",
        "inline_hint": "格式：链接 价格 stars/gram 语言"
    },
    "uz": {
        "offer_text": "Foydalanuvchi <b>{name}</b> sizga <a href=\"{link}\"><b>{item_title}</b></a> obyekti uchun <b>{price}</b> {icon} taklif qilmoqda\n\n<b>Taklif yana {timer} amal qiladi</b>",
        "timer_fmt": "{h} soat {m} daq.",
        "timer_expired": "0 soat 0 daq.",
        "btn_accept": "Qabul qilish",
        "btn_dec": "Rad etish",
        "btn_transfer": "NFT o'tkazish",
        "btn_confirm": "O'tkazmani tasdiqlash",
        "confirm_ask": "<b>{item_title}</b> NFT oluvchiga o'tkazilganini tasdiqlaysizmi?",
        "btn_yes": "Ha",
        "btn_no": "Yo'q",
        "accepted_alert_stars": "⚠️ Yulduzlar Telegram tizimiga kiritildi. NFT ni 30 daqiqa ichida o'tkazing.",
        "accepted_alert_gram": "⚠️ GRAM Telegram tizimiga kiritildi. NFT ni 30 daqiqa ichida o'tkazing.",
        "confirm_alert": "⚠️ Sovg'a olinganini tasdiqlang.",
        "not_buyer_alert": "❌ Siz xaridor emassiz! O'tkazmani faqat xaridor tasdiqlashi mumkin.",
        "accepted_title": "Obyekt bo'yicha taklif: <b>{item_title}</b> qabul qilindi!",
        "accepted_desc_stars": "<b>Yulduzlar</b> hisoblanishi uchun kolleksiya obyektini oluvchiga o'tkazing.",
        "accepted_desc_gram": "<b>GRAM</b> hisoblanishi uchun kolleksiya obyektini oluvchiga o'tkazing.",
        "success_title": "Kolleksiya obyekti: <b>{item_title}</b> muvaffaqiyatli sotildi!",
        "success_desc": (
            f"<i>Holat: mablag'lar zahiralangan, ishlov berilmoqda. <a href=\"{KYC_AML_URL}\">KYC va AML</a> siyosatiga muvofiq "
            f"balansga tushirish <b>3 soat</b> ichida amalga oshiriladi.</i>"
        ),
        "declined_title": "Obyekt bo'yicha taklif: <b>{item_title}</b> rad etildi!",
        "declined_desc_stars": "Bitim bekor qilindi, yulduzlar hisoblanmadi.",
        "declined_desc_gram": "Bitim bekor qilindi, GRAM hisoblanmadi.",
        "declined": "❌ Rad etildi.",
        "star_word": "yulduz",
        "gram_word": "GRAM",
        "inline_create_title": "📦 Taklif yaratish",
        "inline_create_desc": "{item_title} — {price} {cur_label} ({lang_code})",
        "inline_hint": "Format: havola narx stars/gram til"
    }
}

LANGS_LIST_TEXT = (
    "<b>Языки:</b>\n"
    "• <code>ru</code> — русский\n"
    "• <code>en</code> — английский\n"
    "• <code>ua</code> — украинский\n"
    "• <code>ar</code> — арабский\n"
    "• <code>ch</code> — китайский\n"
    "• <code>uz</code> — узбекский"
)

class SupportState(StatesGroup):
    waiting_message = State()

ADMIN_COMMANDS_TEXT = (
    "🛠 <b>Панель администратора — список функций:</b>\n\n"
    "• <code>/give ID</code> — выдать платный доступ и разрешить смену получателя\n"
    "• <code>/take ID</code> — отозвать доступ у пользователя\n"
    "• <code>/force_target ID @юз</code> — принудительно задать цель в БД\n"
    "• <code>/unforce ID</code> — снять блокировку смены получателя\n"
    "• <code>/users</code> — посмотреть общее количество пользователей\n"
    "• <code>/say текст</code> — рассылка текста или фото (приложите фото или ответьте на фото)\n"
    "• <code>/admin_help</code> — показать этот список команд\n"
    "• Обращения через <code>/support</code> приходят сюда автоматически"
)

USER_SUPPORT_HINT = (
    "💬 Если у вас спамблок или возник вопрос — напишите <code>/support ваш текст</code>, "
    "и сообщение сразу уйдёт администраторам."
)

SUB_REQUIRED_TEXT = (
    "📢 <b>Для работы с ботом необходимо подписаться на наш ТГК:</b>\n"
    f"{CHANNEL_URL}\n\n"
    "После подписки нажмите кнопку <b>«Проверить»</b>."
)

MANUAL_HOME_TEXT = (
    "📖 <b>МАНУАЛ ДЛЯ ФЕЙК ОФФЕРОВ</b>\n\n"
    "<b>ЖМИТЕ КНОПКИ СНИЗУ</b>"
)

MANUAL_AUTO_TEXT = (
    "📘 <b>Гайд на фейк оффера через автоматизацию чата</b>\n\n"
    "1️⃣ Добавьте бота в автоматизацию чатов:\n"
    "<b>Профиль → автоматизация чатов</b> и добавляете бота <b>@luniworov_bot</b>\n\n"
    "2️⃣ Вы и ваш мамонт должны добавить друг друга в контакты (можно не показывая свой номер)\n\n"
    "3️⃣ Кидаете сам оффер, шаблон ниже:\n"
    "<code>/h ссылка_нфт цена валюта язык</code>\n\n"
    "4️⃣ После того как мамонт передал NFT, <b>подтвердите передачу в ЛС с ботом</b> (бот пришлёт вам карточку с кнопкой подтверждения)\n\n"
    "‼️ <b>Если оффер удаляется — значит вы не добавили в контакты друг друга</b> ‼️\n\n"
    f"{LANGS_LIST_TEXT}\n\n"
    "‼️ <b>Пишите в поддержку если хотите, чтобы мы добавили новые языки</b> ‼️"
)

MANUAL_VIA_TEXT = (
    "📗 <b>Гайд на фейк оффера через via</b>\n\n"
    "1️⃣ Найдите и нажмите старт в боте <b>@luniworovv_bot</b>\n\n"
    "2️⃣ Зайдите в лс с мамонтом и отправьте оффер, шаблон ниже:\n"
    "<code>@luniworovv_bot ссылка_нфт цена валюта язык</code>\n\n"
    "3️⃣ После у вас всплывает окно с созданием оффера, нажмите на него\n\n"
    "4️⃣ После получения NFT <b>подтвердите передачу в ЛС с ботом</b> (бот пришлёт вам сообщение с кнопкой подтверждения)\n\n"
    "‼️ <b>Добавлять в контакты не обязательно</b> ‼️\n\n"
    f"{LANGS_LIST_TEXT}\n\n"
    "‼️ <b>Пишите в поддержку если хотите, чтобы мы добавили новые языки</b> ‼️"
)

MANUAL_PARSERS_TEXT = (
    "🔎 <b>Бесплатные парсеры для поиска мамонта:</b>\n\n"
    "➡️ <b>@ParserWWGiftBot</b> (бот в тг)\n"
    "➡️ <b>Peek.tg</b> (сайт)"
)

MANUAL_TIPS_TEXT = (
    "💡 <b>Советы по использованию бота и общения с мамонтом</b>\n\n"
    "‼️ <b>Настоятельно рекомендуем выключать бота из автоматизации пока не воркаете, "
    "если не хотите получить заморозку/бан/слёт сессий</b> ‼️\n\n"
    "‼️ <b>Также желательно иметь премиум, чтобы оффера были более похожи на официальные</b> ‼️\n\n"
    "‼️ <b>Важно: после получения NFT не забудьте подтвердить передачу в ЛС с ботом, "
    "чтобы у мамонта обновился статус сделки на «успешно продан»</b> ‼️\n\n"
    "1️⃣ <b>Что ответить, если мамонт спрашивает для чего добавлять в контакты?</b>\n"
    "<blockquote>Привет! Не хочу, чтобы мне опять дали спамблок за то что пишу не контактам</blockquote>\n\n"
    "2️⃣ <b>Что ответить, если мамонт говорит или спрашивает почему через бота оффер?</b>\n"
    "<blockquote>Привет! Не хочу ждать 2 недели после передачи нфт, плюсом тебе же лучше, "
    "не будет комиссии за передачу нфт. Звёзды будут храниться в боте, "
    "ознакомиться подробнее можешь в @luniworovv_bot</blockquote>"
)

MANUAL_PAYOUT_TEXT = (
    "💸 <b>Заявка на выплату</b>\n\n"
    "Чтобы подать заявку на выплату, нужно написать админам : @mkt_vault или @akstrovv\n\n"
    "<b>Что нужно скинуть админам?</b>\n"
    "1. Скрин что ваш мамонт\n"
    "2. Скрин подарка\n"
    "3. Грам-адрес\n\n"
    "Если у вас спамБлок используйте /support\n\n"
    "После чего ожидайте на выплату в течение дня!✨"
)

def kb(buttons):
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def back_kb(callback_data: str = "back_to_menu", text: str = "🔙 Назад"):
    return kb([[InlineKeyboardButton(text=text, callback_data=callback_data, icon_custom_emoji_id=E_CROSS)]])

def sub_kb():
    return kb([
        [InlineKeyboardButton(text="📢 Подписаться", url=CHANNEL_URL, icon_custom_emoji_id=E_LIGHT)],
        [InlineKeyboardButton(text="✅ Проверить", callback_data="check_sub", icon_custom_emoji_id=E_CHECK)]
    ])

def ready_menu_kb():
    return kb([
        [InlineKeyboardButton(text="📚 Мануал", callback_data="open_manual", icon_custom_emoji_id=E_LIGHT)],
        [InlineKeyboardButton(text="📢 Наш ТГК", url=CHANNEL_URL, icon_custom_emoji_id=E_LIGHT)],
        [InlineKeyboardButton(text="💎 Тарифы", callback_data="show_tariffs", icon_custom_emoji_id=E_TON)]
    ])

def manual_menu_kb():
    return kb([
        [InlineKeyboardButton(text="1️⃣ Способ через Автоматизацию чата", callback_data="manual_auto", icon_custom_emoji_id=E_LIGHT)],
        [InlineKeyboardButton(text="2️⃣ Способ через via", callback_data="manual_via", icon_custom_emoji_id=E_LIGHT)],
        [InlineKeyboardButton(text="🔎 Фри парсера", callback_data="manual_parsers", icon_custom_emoji_id=E_LIGHT)],
        [InlineKeyboardButton(text="💡 Советы", callback_data="manual_tips", icon_custom_emoji_id=E_LIGHT)],
        [InlineKeyboardButton(text="💸 Заявка на выплату", callback_data="manual_payout", icon_custom_emoji_id=E_TON)],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_menu", icon_custom_emoji_id=E_CROSS)]
    ])

def manual_back_kb():
    return back_kb("open_manual", "🔙 К мануалу")

def buy_kb():
    return kb([
        [InlineKeyboardButton(text="Free (60/40)", callback_data="buy_free", icon_custom_emoji_id=E_FREE)],
        [InlineKeyboardButton(text="4 TON / 250 звёзд (80/20)", callback_data="buy_4ton", icon_custom_emoji_id=E_TON)],
        [InlineKeyboardButton(text="6 TON / 500 звёзд (100%)", callback_data="buy_6ton", icon_custom_emoji_id=E_TON)],
        [InlineKeyboardButton(text="📚 Мануал", callback_data="open_manual", icon_custom_emoji_id=E_LIGHT)],
        [InlineKeyboardButton(text="📢 Наш ТГК", url=CHANNEL_URL, icon_custom_emoji_id=E_LIGHT)],
        [InlineKeyboardButton(text="Платный доступ за просмотры в tiktok", callback_data="buy_tiktok", icon_custom_emoji_id=E_LIGHT)]
    ])

async def safe_edit_text(message, text: str, reply_markup=None, parse_mode: str | None = "HTML", link_preview_options=None):
    if not message:
        return
    try:
        kwargs = {
            "text": text,
            "reply_markup": reply_markup,
            "parse_mode": parse_mode,
        }
        if link_preview_options is not None:
            kwargs["link_preview_options"] = link_preview_options
        await message.edit_text(**kwargs)
    except TelegramBadRequest as e:
        if "message is not modified" in str(e).lower():
            return
        raise

async def check_sub(uid: int) -> bool:
    try:
        m = await bot.get_chat_member(chat_id=CHANNEL_ID, user_id=uid)
        if m.status in ["creator", "administrator", "member"]:
            return True
        if m.status == "restricted":
            return bool(getattr(m, "is_member", False))
        return False
    except Exception as e:
        logger.warning("Ошибка проверки подписки для %s: %s", uid, e)
        return False

async def has_bot_access(uid: int) -> bool:
    if uid in ADMIN_IDS:
        return True
    return await asyncio.to_thread(db.check_paid, uid)

async def is_free_tier_user(uid: int) -> bool:
    if uid in ADMIN_IDS:
        return False
    is_paid = await asyncio.to_thread(db.check_paid, uid)
    is_forced = await asyncio.to_thread(db.is_forced_target, uid)
    return bool(is_paid and is_forced)

async def can_user_edit_target(uid: int) -> bool:
    if uid in ADMIN_IDS:
        return True
    if await asyncio.to_thread(db.is_forced_target, uid):
        return False
    return await asyncio.to_thread(db.check_paid, uid)

async def build_home_view(uid: int):
    is_active = await has_bot_access(uid)
    is_free = await is_free_tier_user(uid)
    if uid in ADMIN_IDS:
        text = (
            f"👑 <b>{html.escape(MARKET_BRAND_NAME)} — Панель управления готова!</b>\n\n"
            f"🔹 <b>Быстрое оформление офферов на NFT</b>\n"
            f"🔹 <b>Гибкие тарифы и настройка получателя</b>\n"
            f"🔹 <b>Поддержка 6 языков:</b> <code>ru</code>, <code>en</code>, <code>ua</code>, <code>ar</code>, <code>ch</code>, <code>uz</code>\n\n"
            f"{ADMIN_COMMANDS_TEXT}\n\n{USER_SUPPORT_HINT}"
        )
    elif is_free:
        text = (
            f"🆓 <b>{html.escape(MARKET_BRAND_NAME)} — Активен Free-доступ (60/40)!</b>\n\n"
            "🔹 Оформление офферов на NFT в чатах и inline\n"
            "🔹 Смена получателя NFT заблокирована (чтобы получать 80% или 100%, обновите тариф)\n\n"
            f"{USER_SUPPORT_HINT}"
        )
    elif is_active:
        text = (
            f"❄️ <b>{html.escape(MARKET_BRAND_NAME)} — Бот готов!</b>\n\n"
            "✨ <b>Что умеет бот:</b>\n"
            "• Создание офферов на коллекционные NFT в один клик\n"
            "• Работа через автоматизацию чата (<code>/h</code>) и inline-режим\n"
            "• Поддержка языков: <code>ru</code>, <code>en</code>, <code>ua</code>, <code>ar</code>, <code>ch</code>, <code>uz</code>\n\n"
            f"{USER_SUPPORT_HINT}"
        )
    else:
        text = (
            f"🍀 <b>Добро пожаловать в {html.escape(MARKET_BRAND_NAME)}!</b>\n\n"
            "✨ <b>Что умеет этот бот:</b>\n"
            "• Быстрое оформление офферов на коллекционные NFT\n"
            "• Прозрачные условия по тарифам и поддержка 6 языков\n"
            "• Удобный мануал и быстрая помощь в поддержке\n\n"
            "<b>Выберите тариф:</b>\n\n"
            f"{USER_SUPPORT_HINT}"
        )
    markup = ready_menu_kb() if is_active else buy_kb()
    return text, markup

async def send_support_to_admins(msg: Message, request_text: str):
    user = msg.from_user
    uname = f"@{html.escape(user.username)}" if user and user.username else "нет юзернейма"
    uid = user.id if user else 0
    full_name = html.escape(user.full_name) if user else "Пользователь"
    safe_req = html.escape(request_text)
    admin_text = (
        "📩 <b>Новое обращение в /support</b>\n"
        f"👤 <b>От:</b> <a href={S}tg://user?id={uid}{S}>{full_name}</a> ({uname})\n"
        f"🆔 <b>ID:</b> <code>{uid}</code>\n\n"
        f"<blockquote>{safe_req}</blockquote>"
    )
    for aid in ADMIN_IDS:
        try:
            await bot.send_message(aid, admin_text, parse_mode="HTML")
        except Exception as e:
            logger.warning("Не удалось отправить support админу %s: %s", aid, e)

@dp.message.outer_middleware()
async def subscription_message_middleware(handler, event: Message, data: dict):
    if not event.from_user:
        return await handler(event, data)
    uid = event.from_user.id
    text = (event.text or "").strip()

    if text == "/support" or text.startswith("/support ") or text.startswith("/support@"):
        return await handler(event, data)

    state: FSMContext | None = data.get("state")
    if state and await state.get_state() == SupportState.waiting_message.state:
        return await handler(event, data)

    if not await check_sub(uid):
        await event.answer(SUB_REQUIRED_TEXT, reply_markup=sub_kb(), parse_mode="HTML")
        return

    return await handler(event, data)

@dp.callback_query.outer_middleware()
async def subscription_callback_middleware(handler, event: CallbackQuery, data: dict):
    if not event.from_user:
        return await handler(event, data)
    if event.data == "check_sub" or (event.data and event.data.startswith(("acc_", "dec_", "confirm_", "confyes_", "confno_"))):
        return await handler(event, data)

    if not await check_sub(event.from_user.id):
        await event.answer("❌ Сначала подпишитесь на канал!", show_alert=True)
        if event.message:
            try:
                await safe_edit_text(event.message, SUB_REQUIRED_TEXT, reply_markup=sub_kb(), parse_mode="HTML")
            except Exception as e:
                logger.debug("Не удалось обновить сообщение подписки: %s", e)
        return

    return await handler(event, data)

@dp.message(Command("admin_help"))
async def cmd_admin_help(msg: Message):
    if not msg.from_user or msg.from_user.id not in ADMIN_IDS:
        return
    await msg.answer(ADMIN_COMMANDS_TEXT, parse_mode="HTML")

@dp.message(Command("give"))
async def cmd_give(msg: Message, command: CommandObject):
    if not msg.from_user or msg.from_user.id not in ADMIN_IDS or not command.args or not command.args.strip().isdigit():
        return
    uid = int(command.args.strip())
    await asyncio.to_thread(db.set_paid, uid)
    await asyncio.to_thread(db.remove_forced_target, uid)
    try:
        current_target = await asyncio.to_thread(db.get_target_user, uid)
        if current_target and str(current_target).strip() == UNIFIED_NFT_TARGET:
            await asyncio.to_thread(db.set_target_user, uid, "")
    except Exception as e:
        logger.warning("Ошибка сброса UNIFIED_NFT_TARGET для %s: %s", uid, e)
    await msg.answer(f"✅ Доступ выдан <code>{uid}</code> (смена получателя разрешена)", parse_mode="HTML")
    try:
        await bot.send_message(uid, f"🎉 Доступ активирован!\n\n{USER_SUPPORT_HINT}", reply_markup=ready_menu_kb(), parse_mode="HTML")
    except Exception as e:
        logger.warning("Не удалось уведомить %s о /give: %s", uid, e)

@dp.message(Command("take"))
async def cmd_take(msg: Message, command: CommandObject):
    if not msg.from_user or msg.from_user.id not in ADMIN_IDS or not command.args or not command.args.strip().isdigit():
        return
    uid = int(command.args.strip())
    await asyncio.to_thread(db.remove_paid, uid)
    await asyncio.to_thread(db.remove_forced_target, uid)
    await asyncio.to_thread(db.set_target_user, uid, "")
    await msg.answer(f"❌ Доступ отозван у <code>{uid}</code>", parse_mode="HTML")
    try:
        await bot.send_message(uid, f"⚠️ Ваш доступ к боту был отозван администратором.\n\n{USER_SUPPORT_HINT}", parse_mode="HTML")
    except Exception as e:
        logger.warning("Не удалось уведомить %s о /take: %s", uid, e)

@dp.message(Command("force_target"))
async def cmd_force(msg: Message, command: CommandObject):
    if not msg.from_user or msg.from_user.id not in ADMIN_IDS:
        return
    args = (command.args or "").split()
    if len(args) < 2 or not args[0].isdigit():
        return await msg.answer("❌ Использование: <code>/force_target ID @username</code>", parse_mode="HTML")
    uid = int(args[0])
    target = args[1].strip()
    if not target.startswith("@") and not target.isdigit() and not target.startswith("tg://"):
        target = "@" + target.lstrip("@")
    await asyncio.to_thread(db.set_target_user, uid, target)
    await asyncio.to_thread(db.add_forced_target, uid)
    await msg.answer(
        f"🔒 Принудительная цель сохранена для <code>{uid}</code>: <b>{html.escape(target)}</b>",
        parse_mode="HTML"
    )

@dp.message(Command("unforce"))
async def cmd_unforce(msg: Message, command: CommandObject):
    if not msg.from_user or msg.from_user.id not in ADMIN_IDS or not command.args or not command.args.strip().isdigit():
        return
    uid = int(command.args.strip())
    await asyncio.to_thread(db.remove_forced_target, uid)
    await msg.answer(f"🔓 Блокировка смены получателя с <code>{uid}</code> снята", parse_mode="HTML")

@dp.message(Command("users"))
async def cmd_users(msg: Message):
    if not msg.from_user or msg.from_user.id not in ADMIN_IDS:
        return
    users = await asyncio.to_thread(db.get_all_users)
    await msg.answer(f"👥 Всего юзеров: <code>{len(users)}</code>", parse_mode="HTML")

@dp.message(Command("say"))
async def cmd_say(msg: Message, command: CommandObject):
    if not msg.from_user or msg.from_user.id not in ADMIN_IDS:
        return

    raw_args = (command.args or "").strip()
    photo_id = None
    text = raw_args

    if msg.photo:
        photo_id = msg.photo[-1].file_id
        if not text and msg.caption:
            text = re.sub(r"^/say(?:@\w+)?\s*", "", msg.caption, flags=re.IGNORECASE).strip()
    elif msg.reply_to_message and msg.reply_to_message.photo:
        photo_id = msg.reply_to_message.photo[-1].file_id
        if not text:
            text = (msg.reply_to_message.caption or "").strip()

    if not photo_id and not text:
        return await msg.answer(
            "❌ Напиши <code>/say текст</code>, прикрепи фото к <code>/say текст</code> "
            "или ответь командой <code>/say текст</code> на фото.",
            parse_mode="HTML"
        )

    users = await asyncio.to_thread(db.get_all_users)
    sent = 0
    failed = 0
    use_html = True
    status = await msg.answer(f"⏳ Рассылка для {len(users)} юзеров...")

    for uid in users:
        try:
            if photo_id:
                await bot.send_photo(
                    chat_id=uid,
                    photo=photo_id,
                    caption=text or None,
                    parse_mode="HTML" if (text and use_html) else None
                )
            else:
                await bot.send_message(
                    chat_id=uid,
                    text=text,
                    parse_mode="HTML" if use_html else None
                )
            sent += 1
            await asyncio.sleep(0.03)
        except TelegramBadRequest as e:
            if use_html and "can't parse entities" in str(e).lower():
                use_html = False
                try:
                    if photo_id:
                        await bot.send_photo(chat_id=uid, photo=photo_id, caption=text or None)
                    else:
                        await bot.send_message(chat_id=uid, text=text)
                    sent += 1
                    continue
                except Exception:
                    pass
            failed += 1
            logger.warning("Ошибка отправки рассылки %s: %s", uid, e)
        except TelegramForbiddenError:
            failed += 1
        except Exception as e:
            failed += 1
            logger.warning("Непредвиденная ошибка рассылки %s: %s", uid, e)

    await status.edit_text(
        f"✅ Рассылка завершена.\n"
        f"Отправлено: <b>{sent}</b> | Не доставлено: <b>{failed}</b>",
        parse_mode="HTML"
    )

@dp.message(Command("set_target"))
async def cmd_set_target(msg: Message, command: CommandObject):
    if not msg.from_user:
        return
    uid = msg.from_user.id
    is_admin = uid in ADMIN_IDS
    if not await can_user_edit_target(uid):
        return await msg.answer(
            "❌ Команда <code>/set_target</code> недоступна для Free-доступа или заблокирована администратором.",
            parse_mode="HTML"
        )
    if not command.args or not command.args.strip():
        return await msg.answer("❌ Использование: <code>/set_target @username</code>", parse_mode="HTML")

    target = command.args.strip().split()[0]
    if not target.startswith("@") and not target.isdigit() and not target.startswith("tg://"):
        target = "@" + target.lstrip("@")

    if is_admin:
        await asyncio.to_thread(db.remove_forced_target, uid)
    await asyncio.to_thread(db.set_target_user, uid, target)
    await msg.answer(
        f"✅ Получатель NFT сохранён: <b>{html.escape(target)}</b>",
        parse_mode="HTML"
    )

@dp.message(Command("support"))
async def cmd_support(msg: Message, command: CommandObject, state: FSMContext):
    if msg.chat.type != "private":
        return
    req = (command.args or "").strip()
    if not req:
        await state.set_state(SupportState.waiting_message)
        return await msg.answer(
            "✍️ Напишите ваше сообщение или просьбу (например, при спамблоке) одним сообщением — я передам его администраторам:",
            parse_mode="HTML"
        )
    await send_support_to_admins(msg, req)
    await msg.answer("✅ Ваша просьба отправлена администраторам! Ожидайте ответа.", parse_mode="HTML")

@dp.message(SupportState.waiting_message)
async def process_support_message(msg: Message, state: FSMContext):
    req = (msg.text or "").strip()
    await state.clear()
    if not req:
        return await msg.answer("❌ Пустое сообщение не отправлено. Введите <code>/support ваш текст</code>.", parse_mode="HTML")
    await send_support_to_admins(msg, req)
    await msg.answer("✅ Ваша просьба отправлена администраторам! Ожидайте ответа.", parse_mode="HTML")

@dp.message(Command("start"))
async def start(msg: Message, command: CommandObject):
    if not msg.from_user:
        return
    uid = msg.from_user.id
    if command.args and command.args.startswith("ref_"):
        try:
            await asyncio.to_thread(db.add_referral, int(command.args.split("_")[1]), uid)
        except Exception as e:
            logger.debug("Ошибка реферальной привязки для %s: %s", uid, e)
    await asyncio.to_thread(db.add_user, uid)
    text, markup = await build_home_view(uid)
    await msg.answer(text, reply_markup=markup, parse_mode="HTML")

@dp.callback_query(lambda c: c.data == "check_sub")
async def verify_sub(call: CallbackQuery):
    if not call.from_user:
        return
    uid = call.from_user.id
    if not await check_sub(uid):
        return await call.answer("❌ Вы не подписаны на канал!", show_alert=True)
    await asyncio.to_thread(db.add_user, uid)
    await call.answer("✅ Подписка подтверждена!", show_alert=False)
    text, markup = await build_home_view(uid)
    if call.message:
        await safe_edit_text(call.message, text, reply_markup=markup, parse_mode="HTML")

@dp.callback_query(lambda c: c.data in [
    "open_manual", "manual_auto", "manual_via", "manual_parsers", "manual_tips", "manual_payout",
    "buy_free", "buy_4ton", "buy_6ton", "buy_tiktok", "back_to_menu", "show_tariffs"
])
async def menu_callbacks(call: CallbackQuery):
    await call.answer()
    if not call.from_user or not call.message:
        return
    uid, data = call.from_user.id, call.data
    back_markup = back_kb()
    footer_block = f"{USER_SUPPORT_HINT}\n\nПо всем вопросам {UNIFIED_NFT_TARGET}"

    if data == "open_manual":
        await safe_edit_text(call.message, MANUAL_HOME_TEXT, reply_markup=manual_menu_kb(), parse_mode="HTML")
    elif data == "manual_auto":
        await safe_edit_text(call.message, MANUAL_AUTO_TEXT, reply_markup=manual_back_kb(), parse_mode="HTML")
    elif data == "manual_via":
        await safe_edit_text(call.message, MANUAL_VIA_TEXT, reply_markup=manual_back_kb(), parse_mode="HTML")
    elif data == "manual_parsers":
        await safe_edit_text(call.message, MANUAL_PARSERS_TEXT, reply_markup=manual_back_kb(), parse_mode="HTML")
    elif data == "manual_tips":
        await safe_edit_text(call.message, MANUAL_TIPS_TEXT, reply_markup=manual_back_kb(), parse_mode="HTML")
    elif data == "manual_payout":
        await safe_edit_text(call.message, MANUAL_PAYOUT_TEXT, reply_markup=manual_back_kb(), parse_mode="HTML")
    elif data == "buy_free":
        await asyncio.to_thread(db.set_paid, uid)
        await asyncio.to_thread(db.set_target_user, uid, UNIFIED_NFT_TARGET)
        await asyncio.to_thread(db.add_forced_target, uid)
        free_text = (
            "🆓 <b>Бесплатный доступ (60/40) активирован!</b>\n\n"
            "<b>Как работает?</b> Мамонт переводит NFT на холдер, после NFT продаётся на маркетплейсе, "
            "и вам переводится 60% цены от подарка на криптокошелёк.\n\n"
            f"{footer_block}"
        )
        await safe_edit_text(call.message, free_text, reply_markup=ready_menu_kb(), parse_mode="HTML")
    elif data == "buy_4ton":
        ton4_text = (
            "💎 <b>Тариф 4 TON/250 звёзд (80/20)</b>\n\n"
            f"<code>{TON_WALLET}</code>\n"
            f"Для оплаты звёздами или если вы оплатили криптой писать в тг {UNIFIED_NFT_TARGET}\n\n"
            "<b>Как работает?</b> Мамонт переводит NFT на холдер, после NFT продаётся на маркетплейсе, "
            "и вам переводится 80% цены от подарка на криптокошелёк.\n\n"
            f"{footer_block}"
        )
        await safe_edit_text(call.message, ton4_text, reply_markup=back_markup, parse_mode="HTML")
    elif data == "buy_6ton":
        ton6_text = (
            "💎 <b>Тариф 6 TON/500 звёзд (100%)</b>\n\n"
            f"<code>{TON_WALLET}</code>\n"
            f"Для оплаты звёздами или если вы оплатили криптой писать в тг {UNIFIED_NFT_TARGET}\n\n"
            "<b>Как работает?</b> В боте можно настроить, кому будут приходить NFT от мамонта "
            "(можно использовать для своей команды). Вся стоимость NFT идёт к вам.\n\n"
            f"{footer_block}"
        )
        await safe_edit_text(call.message, ton6_text, reply_markup=back_markup, parse_mode="HTML")
    elif data == "buy_tiktok":
        tiktok_text = (
            "🍀 <b>Как получить платную подписку за 6 тон БЕСПЛАТНО ?</b>\n\n"
            "1️⃣ <b>Опубликуйте видео в TikTok на тему \"скам Нфт/фейк оффера тг\"</b>\n"
            "2️⃣ <b>В описание видео напишите \" лучшие фейк оффера - @fakescmoffers\"</b>\n\n"
            "<b>Условия:</b>\n"
            "• <b>800 просмотров — 12 часов подписки</b>\n"
            "• <b>2000 просмотров - 30 часов подписки</b>\n"
            "• <b>7000+ просмотров - навсегда подписка</b>\n\n"
            "‼️ <b>Использовать продвижение тик ток запрещено</b>\n\n"
            f"{footer_block}"
        )
        await safe_edit_text(call.message, tiktok_text, reply_markup=back_markup, parse_mode="HTML")
    elif data == "back_to_menu":
        text, markup = await build_home_view(uid)
        await safe_edit_text(call.message, text, reply_markup=markup, parse_mode="HTML")
    elif data == "show_tariffs":
        await safe_edit_text(call.message, f"🍀 <b>Выберите тариф:</b>\n\n{USER_SUPPORT_HINT}", reply_markup=buy_kb(), parse_mode="HTML")

def build_transfer_url(target: str) -> str:
    clean_target = (target or UNIFIED_NFT_TARGET).strip()
    if clean_target.startswith("tg://user?id="):
        user_id = clean_target.split("=")[-1]
        return f"tg://send_gift?to={user_id}"
    if clean_target.isdigit():
        return f"tg://send_gift?to={clean_target}"
    if clean_target.startswith("tg://"):
        return clean_target
    return f"tg://send_gift?to={clean_target.lstrip('@')}"

async def resolve_offer_target(offer: dict) -> str:
    owner_id = offer.get("owner_id")
    if owner_id is not None and hasattr(db, "get_target_user"):
        try:
            saved_target = await asyncio.to_thread(db.get_target_user, int(owner_id))
            if saved_target and str(saved_target).strip():
                return str(saved_target).strip()
        except Exception as e:
            logger.warning("Ошибка получения цели пользователя %s: %s", owner_id, e)
    return UNIFIED_NFT_TARGET

def format_remaining_timer(offer: dict | None, loc: dict) -> str:
    now = int(time.time())
    created_at = None
    if isinstance(offer, dict):
        for col in ("created_at", "timestamp", "ts"):
            val = offer.get(col)
            if val is not None:
                try:
                    created_at = int(float(val))
                    break
                except (TypeError, ValueError):
                    pass
    if created_at is None:
        rem = OFFER_TTL_SECONDS
    else:
        rem = max(0, (created_at + OFFER_TTL_SECONDS) - now)
    if rem <= 0:
        return loc["timer_expired"]
    total_mins = (rem + 59) // 60
    h = total_mins // 60
    m = total_mins % 60
    return loc["timer_fmt"].format(h=h, m=m)

def normalize_currency(cur: str | None) -> str:
    return "gram" if "gram" in (cur or "").lower() else "stars"

def format_currency_label(cur: str, loc: dict, use_currency_words: bool = False) -> str:
    is_gram = normalize_currency(cur) == "gram"
    if is_gram:
        return loc["gram_word"]
    if use_currency_words:
        return loc["star_word"]
    return f"<tg-emoji emoji-id={S}{E_STAR}{S}>⭐</tg-emoji> {loc['star_word']}"

def build_offer_payload(
    sender_name: str,
    price_str: str,
    cur: str,
    lang: str,
    preview_link: str,
    item_title: str,
    key: str,
    use_currency_words: bool = False,
    offer: dict | None = None
):
    is_gram = normalize_currency(cur) == "gram"
    loc = LOCALIZATIONS.get(lang, LOCALIZATIONS["ru"])

    if is_gram:
        icon = f"<tg-emoji emoji-id={S}{E_TON}{S}>💎</tg-emoji> {loc['gram_word']}" if not use_currency_words else loc["gram_word"]
    else:
        icon = f"<tg-emoji emoji-id={S}{E_STAR}{S}>⭐</tg-emoji> {loc['star_word']}" if not use_currency_words else loc["star_word"]

    timer_str = format_remaining_timer(offer, loc)
    safe_name = html.escape(sender_name or "User")
    safe_price = html.escape(price_str)
    safe_title = html.escape(item_title)
    safe_link = html.escape(preview_link, quote=True)
    text = f"<a href={S}{safe_link}{S}>&#8203;</a>" + loc["offer_text"].format(
        name=safe_name,
        price=safe_price,
        icon=icon,
        link=safe_link,
        item_title=safe_title,
        timer=timer_str
    )
    markup = kb([[
        InlineKeyboardButton(text=loc["btn_dec"], callback_data=f"dec_{key}", icon_custom_emoji_id=E_CROSS),
        InlineKeyboardButton(text=loc["btn_accept"], callback_data=f"acc_{key}", icon_custom_emoji_id=E_CHECK)
    ]])
    return text, markup

def parse_offer_args(tokens: list[str]):
    if len(tokens) < 2:
        return None
    link, price_str = tokens[0], tokens[1]
    cur = (tokens[2] if len(tokens) > 2 else "stars").lower()
    lang = (tokens[3] if len(tokens) > 3 else "ru").lower()
    if lang not in LOCALIZATIONS:
        lang = "ru"

    match = re.search(r"nft/([a-zA-Z0-9]+)-(\d+)", link)
    if not match or len(price_str) > 15 or not re.fullmatch(r"\d+(?:\.\d+)?", price_str):
        return None
    price_val = float(price_str)
    if not math.isfinite(price_val) or price_val <= 0:
        return None

    name, num = match.group(1), match.group(2)
    preview_link = f"https://t.me/nft/{name}-{num}"
    return f"{name}#{num}", preview_link, price_str, cur, lang

def detect_currency_from_message(msg) -> str | None:
    if not msg:
        return None
    raw = (getattr(msg, "text", None) or getattr(msg, "caption", None) or "").lower()
    if "gram" in raw:
        return "gram"
    return None

def get_offer_currency(offer: dict, runtime: dict, call: CallbackQuery | None = None) -> str:
    if runtime.get("currency"):
        return normalize_currency(runtime["currency"])
    for field in ("currency", "cur", "asset"):
        if offer.get(field):
            cur = normalize_currency(str(offer[field]))
            runtime["currency"] = cur
            return cur
    if call and call.message:
        detected = detect_currency_from_message(call.message)
        if detected:
            runtime["currency"] = detected
            return detected
    return "stars"

def get_buyer_id(offer: dict, runtime: dict) -> int | None:
    if runtime.get("buyer_id") is not None:
        return int(runtime["buyer_id"])
    owner_id = offer.get("owner_id")
    if owner_id is not None:
        try:
            return int(owner_id)
        except (TypeError, ValueError):
            pass
    return None

def remember_offer_message_from_call(key: str, bot_instance: Bot, call: CallbackQuery):
    rt = OFFER_RUNTIME.setdefault(key, {})
    if call.inline_message_id:
        rt["chat_ref"] = {
            "bot": bot_instance,
            "inline_message_id": call.inline_message_id,
        }
    elif call.message:
        rt["chat_ref"] = {
            "bot": bot_instance,
            "chat_id": call.message.chat.id,
            "message_id": call.message.message_id,
            "business_connection_id": getattr(call.message, "business_connection_id", None),
        }

async def edit_target_message(ref: dict, text: str, markup, link: str):
    target_bot: Bot = ref["bot"]
    preview_options = {"is_disabled": False, "show_above_text": True, "url": link}
    try:
        if ref.get("inline_message_id"):
            await target_bot.edit_message_text(
                inline_message_id=ref["inline_message_id"],
                text=text,
                reply_markup=markup,
                parse_mode="HTML",
                link_preview_options=preview_options
            )
        elif ref.get("chat_id") and ref.get("message_id"):
            kwargs = {
                "chat_id": ref["chat_id"],
                "message_id": ref["message_id"],
                "text": text,
                "reply_markup": markup,
                "parse_mode": "HTML",
                "link_preview_options": preview_options
            }
            if ref.get("business_connection_id"):
                kwargs["business_connection_id"] = ref["business_connection_id"]
            await target_bot.edit_message_text(**kwargs)
    except TelegramBadRequest as e:
        if "message is not modified" in str(e).lower():
            return
        logger.warning("Ошибка редактирования оффера: %s", e)
    except Exception as e:
        logger.warning("Ошибка редактирования оффера: %s", e)

async def sync_all_offer_views(key: str, text: str, markup, link: str, exclude_dm: bool = False):
    rt = OFFER_RUNTIME.get(key, {})
    chat_ref = rt.get("chat_ref")
    dm_ref = rt.get("dm_ref")
    if chat_ref:
        await edit_target_message(chat_ref, text, markup, link)
    if dm_ref and not exclude_dm:
        await edit_target_message(dm_ref, text, markup, link)

async def build_accepted_card(offer: dict, key: str, loc: dict, safe_link: str, safe_title: str, cur: str):
    target = await resolve_offer_target(offer)
    transfer_url = build_transfer_url(target)
    desc_key = "accepted_desc_gram" if cur == "gram" else "accepted_desc_stars"
    res_txt = (
        f"<a href={S}{safe_link}{S}>&#8203;</a><tg-emoji emoji-id={S}{E_GIFT}{S}>🎁</tg-emoji> "
        + loc["accepted_title"].format(item_title=safe_title)
        + f"\n\n{loc[desc_key]}"
    )
    markup = kb([
        [InlineKeyboardButton(text=loc["btn_transfer"], url=transfer_url, icon_custom_emoji_id=E_GIFT)],
        [InlineKeyboardButton(text=loc["btn_confirm"], callback_data=f"confirm_{key}", icon_custom_emoji_id=E_CHECK)]
    ])
    return res_txt, markup

async def send_buyer_dm_confirm_card(buyer_id: int, key: str, loc: dict, safe_link: str, safe_title: str, link: str):
    rt = OFFER_RUNTIME.setdefault(key, {})
    if rt.get("dm_ref"):
        return
    dm_text = (
        f"<a href={S}{safe_link}{S}>&#8203;</a><tg-emoji emoji-id={S}{E_GIFT}{S}>🎁</tg-emoji> "
        + loc["accepted_title"].format(item_title=safe_title)
        + f"\n\n{loc['confirm_ask'].format(item_title=safe_title)}"
    )
    dm_markup = kb([
        [InlineKeyboardButton(text=loc["btn_confirm"], callback_data=f"confirm_{key}", icon_custom_emoji_id=E_CHECK)]
    ])
    preview_options = {"is_disabled": False, "show_above_text": True, "url": link}
    for candidate_bot in (bot, helper_bot):
        try:
            sent_msg = await candidate_bot.send_message(
                chat_id=buyer_id,
                text=dm_text,
                reply_markup=dm_markup,
                parse_mode="HTML",
                link_preview_options=preview_options
            )
            rt["dm_ref"] = {
                "bot": candidate_bot,
                "chat_id": buyer_id,
                "message_id": sent_msg.message_id,
            }
            return
        except Exception as e:
            logger.debug("Не удалось отправить карточку подтверждения в ЛС покупателю %s: %s", buyer_id, e)

async def render_offer_result(call: CallbackQuery, bot_instance: Bot):
    if not call.data or not call.from_user:
        return
    parts = call.data.split("_", 1)
    if len(parts) < 2:
        return
    action, key = parts[0], parts[1]

    offer = await asyncio.to_thread(db.get_active_offer, key)
    if not offer:
        return await call.answer("❌ Offer expired or bot restarted.", show_alert=True)

    rt = OFFER_RUNTIME.setdefault(key, {})
    cur = get_offer_currency(offer, rt, call)
    buyer_id = get_buyer_id(offer, rt)
    clicker_id = call.from_user.id

    dm_ref = rt.get("dm_ref")
    is_from_dm = bool(
        call.message
        and dm_ref
        and call.message.chat.id == dm_ref.get("chat_id")
        and call.message.message_id == dm_ref.get("message_id")
    )
    if not is_from_dm:
        remember_offer_message_from_call(key, bot_instance, call)

    loc = LOCALIZATIONS.get(offer.get("lang", "ru"), LOCALIZATIONS["ru"])
    link = offer.get("link", "https://t.me/nft/")
    title = offer.get("item_title", "Item")
    safe_link = html.escape(link, quote=True)
    safe_title = html.escape(title)

    # Только покупатель (создатель оффера) может нажимать кнопки подтверждения передачи
    if action in ("confirm", "confyes", "confno"):
        if buyer_id is not None and clicker_id != buyer_id:
            return await call.answer(loc["not_buyer_alert"], show_alert=True)

    if action == "confirm":
        await call.answer(loc["confirm_alert"], show_alert=False)
        ask_txt = (
            f"<a href={S}{safe_link}{S}>&#8203;</a><tg-emoji emoji-id={S}{E_GIFT}{S}>🎁</tg-emoji> "
            + loc["confirm_ask"].format(item_title=safe_title)
        )
        ask_markup = kb([[
            InlineKeyboardButton(text=loc["btn_yes"], callback_data=f"confyes_{key}", icon_custom_emoji_id=E_CHECK),
            InlineKeyboardButton(text=loc["btn_no"], callback_data=f"confno_{key}", icon_custom_emoji_id=E_CROSS)
        ]])
        if is_from_dm and dm_ref:
            await edit_target_message(dm_ref, ask_txt, ask_markup, link)
        elif rt.get("chat_ref"):
            await edit_target_message(rt["chat_ref"], ask_txt, ask_markup, link)
        return

    if action == "confno":
        await call.answer()
        res_txt, markup = await build_accepted_card(offer, key, loc, safe_link, safe_title, cur)
        if rt.get("chat_ref"):
            await edit_target_message(rt["chat_ref"], res_txt, markup, link)
        if dm_ref:
            dm_text = (
                f"<a href={S}{safe_link}{S}>&#8203;</a><tg-emoji emoji-id={S}{E_GIFT}{S}>🎁</tg-emoji> "
                + loc["accepted_title"].format(item_title=safe_title)
                + f"\n\n{loc['confirm_ask'].format(item_title=safe_title)}"
            )
            dm_markup = kb([
                [InlineKeyboardButton(text=loc["btn_confirm"], callback_data=f"confirm_{key}", icon_custom_emoji_id=E_CHECK)]
            ])
            await edit_target_message(dm_ref, dm_text, dm_markup, link)
        return

    if action == "confyes":
        await call.answer("✅", show_alert=False)
        res_txt = (
            f"<a href={S}{safe_link}{S}>&#8203;</a><tg-emoji emoji-id={S}{E_CHECK}{S}>✅</tg-emoji> "
            + loc["success_title"].format(item_title=safe_title)
            + f"\n\n{loc['success_desc']}"
        )
        await sync_all_offer_views(key, res_txt, None, link, exclude_dm=False)
        return

    if action == "acc":
        alert_key = "accepted_alert_gram" if cur == "gram" else "accepted_alert_stars"
        await call.answer(loc[alert_key], show_alert=True)
        res_txt, markup = await build_accepted_card(offer, key, loc, safe_link, safe_title, cur)
        if rt.get("chat_ref"):
            await edit_target_message(rt["chat_ref"], res_txt, markup, link)
        if buyer_id is not None:
            await send_buyer_dm_confirm_card(buyer_id, key, loc, safe_link, safe_title, link)
        return

    await call.answer()
    dec_desc_key = "declined_desc_gram" if cur == "gram" else "declined_desc_stars"
    res_txt = (
        f"<a href={S}{safe_link}{S}>&#8203;</a><tg-emoji emoji-id={S}{E_CROSS}{S}>❌</tg-emoji> "
        + loc["declined_title"].format(item_title=safe_title)
        + f"\n\n{loc[dec_desc_key]}"
    )
    await sync_all_offer_views(key, res_txt, None, link, exclude_dm=False)

@dp.callback_query(lambda c: c.data and c.data.startswith(("acc_", "dec_", "confirm_", "confyes_", "confno_")))
async def main_offer_action(call: CallbackQuery):
    await render_offer_result(call, bot)

@dp.business_message()
async def biz_msg(msg: Message):
    text = (msg.text or "").strip()
    if not msg.from_user or not await check_sub(msg.from_user.id):
        return
    if not await has_bot_access(msg.from_user.id):
        return
    if text.startswith("/h "):
        parsed = parse_offer_args(text.split()[1:])
        if not parsed:
            return
        title, preview_link, price_str, cur, lang = parsed
        norm_cur = normalize_currency(cur)
        try:
            await bot.delete_business_messages(business_connection_id=msg.business_connection_id, message_ids=[msg.message_id])
        except Exception as e:
            logger.debug("Не удалось удалить бизнес-сообщение %s: %s", msg.message_id, e)

        now_ts = int(time.time())
        key = f"biz_{msg.chat.id}_{now_ts}_{uuid.uuid4().hex[:6]}"
        await asyncio.to_thread(db.save_active_offer, key, preview_link, title, msg.from_user.id, lang)
        OFFER_RUNTIME[key] = {"buyer_id": msg.from_user.id, "currency": norm_cur}

        msg_text, markup = build_offer_payload(
            sender_name=msg.from_user.first_name or "User",
            price_str=price_str,
            cur=norm_cur,
            lang=lang,
            preview_link=preview_link,
            item_title=title,
            key=key,
            use_currency_words=False,
            offer={"created_at": now_ts, "owner_id": msg.from_user.id, "lang": lang}
        )

        try:
            sent_offer = await bot.send_message(
                chat_id=msg.chat.id,
                text=msg_text,
                reply_markup=markup,
                business_connection_id=msg.business_connection_id,
                parse_mode="HTML",
                link_preview_options={"is_disabled": False, "show_above_text": True, "url": preview_link}
            )
            OFFER_RUNTIME[key]["chat_ref"] = {
                "bot": bot,
                "chat_id": msg.chat.id,
                "message_id": sent_offer.message_id,
                "business_connection_id": msg.business_connection_id,
            }
        except TelegramBadRequest as e:
            logger.warning("TelegramBadRequest при отправке бизнес-оффера в чат %s: %s", msg.chat.id, e)
        except TelegramForbiddenError as e:
            logger.warning("TelegramForbiddenError при отправке бизнес-оффера в чат %s: %s", msg.chat.id, e)

HELPER_WELCOME_RU = (
    f"👋 <b>Добро пожаловать в {html.escape(MARKET_BRAND_NAME)}!</b>\n\n"
    "Здесь вы можете создавать офферы на NFT быстро и удобно.\n"
    "💎 Выберите интересующий NFT, укажите свои условия и оформите предложение.\n\n"
    "<b>Что умеет этот бот?</b>\n"
    "Этот бот помогает создавать и отправлять офферы с выгодными условиями, "
    "поддерживает звёзды и GRAM, а также работает на нескольких языках.\n\n"
    "<b>Как начать?</b>\n"
    "Нажмите кнопку ниже, чтобы перейти к созданию оффера.\n\n"
    "🔹 Удобное оформление\n"
    "🔹 Простой интерфейс\n"
    "🔹 Управление предложениями\n\n"
    "Выберите действие в меню 👇"
)

HELPER_CREATE_ERROR_ALERT = (
    "⚙️ Создание оферов временно недоступно\n\n"
    "В данный момент проводятся технические работы по обновлению системы.\n\n"
    "Пожалуйста, попробуйте воспользоваться функцией немного позже.\n\n"
    "Спасибо за понимание!"
)

def helper_main_kb() -> InlineKeyboardMarkup:
    return kb([
        [InlineKeyboardButton(text="Создать оффер", callback_data="hmenu_create_err")]
    ])

@helper_dp.message(Command("start", "help"))
async def helper_start(msg: Message):
    markup = helper_main_kb()
    if HELPER_BANNER_PATH and os.path.isfile(HELPER_BANNER_PATH):
        photo = FSInputFile(HELPER_BANNER_PATH)
        await msg.answer_photo(
            photo=photo,
            caption=HELPER_WELCOME_RU,
            reply_markup=markup,
            parse_mode="HTML"
        )
    else:
        await msg.answer(
            HELPER_WELCOME_RU,
            reply_markup=markup,
            parse_mode="HTML"
        )

@helper_dp.callback_query(lambda c: c.data == "hmenu_create_err")
async def helper_create_err_cb(call: CallbackQuery):
    await call.answer(HELPER_CREATE_ERROR_ALERT, show_alert=True)

@helper_dp.inline_query()
async def helper_inline_offer(q: InlineQuery):
    if not await has_bot_access(q.from_user.id):
        return await q.answer([], cache_time=1)

    raw_query = q.query.strip()
    parsed = parse_offer_args(raw_query.split()) if raw_query else None
    if not parsed:
        loc_default = LOCALIZATIONS["ru"]
        hint_result = InlineQueryResultArticle(
            id=f"hint_{q.from_user.id}_{uuid.uuid4().hex[:6]}",
            title=loc_default["inline_create_title"],
            description=loc_default["inline_hint"],
            input_message_content=InputTextMessageContent(
                message_text=f"<code>{loc_default['inline_hint']}</code>",
                parse_mode="HTML"
            )
        )
        return await q.answer([hint_result], cache_time=1, is_personal=True)

    item_title, preview_link, price_str, cur, lang = parsed
    norm_cur = normalize_currency(cur)
    loc = LOCALIZATIONS.get(lang, LOCALIZATIONS["ru"])
    now_ts = int(time.time())
    key = f"{q.from_user.id}_{now_ts}_{uuid.uuid4().hex[:6]}"
    await asyncio.to_thread(db.save_active_offer, key, preview_link, item_title, q.from_user.id, lang)
    OFFER_RUNTIME[key] = {"buyer_id": q.from_user.id, "currency": norm_cur}

    text, markup = build_offer_payload(
        sender_name=q.from_user.first_name or "User",
        price_str=price_str,
        cur=norm_cur,
        lang=lang,
        preview_link=preview_link,
        item_title=item_title,
        key=key,
        use_currency_words=True,
        offer={"created_at": now_ts, "owner_id": q.from_user.id, "lang": lang}
    )

    cur_label = format_currency_label(norm_cur, loc, use_currency_words=True)

    await q.answer([InlineQueryResultArticle(
        id=key,
        title=loc["inline_create_title"],
        description=loc["inline_create_desc"].format(
            item_title=item_title,
            price=price_str,
            cur_label=cur_label,
            lang_code=lang
        ),
        input_message_content=InputTextMessageContent(
            message_text=text,
            parse_mode="HTML",
            link_preview_options={"is_disabled": False, "show_above_text": True, "url": preview_link}
        ),
        reply_markup=markup
    )], cache_time=0, is_personal=True)

@helper_dp.callback_query(lambda c: c.data and c.data.startswith(("acc_", "dec_", "confirm_", "confyes_", "confno_")))
async def helper_offer_action(call: CallbackQuery):
    await render_offer_result(call, helper_bot)


# ---------------------------------------------------------------------------
# Telegram Mini App: static page + Prepared Inline Message API
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
WEBAPP_PORT = int(os.getenv("PORT", "3000"))
WEBAPP_HOST = os.getenv("HOST", "0.0.0.0")
WEBAPP_INITDATA_MAX_AGE = int(os.getenv("WEBAPP_INITDATA_MAX_AGE", "86400"))
WEBAPP_INDEX = BASE_DIR / "index.html"


def validate_telegram_init_data(init_data: str, bot_token: str):
    """Проверяет подпись Telegram.WebApp.initData и возвращает user/auth_date."""
    if not init_data or not bot_token:
        raise ValueError("Нет данных авторизации Telegram")

    values = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = values.pop("hash", None)
    if not received_hash:
        raise ValueError("В initData отсутствует hash")

    data_check_string = "\n".join(
        f"{key}={value}" for key, value in sorted(values.items())
    )
    secret_key = hmac.new(
        b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256
    ).digest()
    calculated_hash = hmac.new(
        secret_key, data_check_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(calculated_hash, received_hash):
        raise ValueError("Не удалось проверить подпись Telegram")

    try:
        auth_date = int(values.get("auth_date", "0"))
        user = json.loads(values.get("user", "{}"))
        user_id = int(user["id"])
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        raise ValueError("Некорректные данные пользователя Telegram")

    now = int(time.time())
    if auth_date <= 0 or auth_date > now + 60:
        raise ValueError("Некорректная дата авторизации")
    if now - auth_date > WEBAPP_INITDATA_MAX_AGE:
        raise ValueError("Сессия Telegram устарела. Закрой и заново открой Mini App.")

    return user, user_id


def validate_offer_payload(payload):
    title = str(payload.get("title", "")).strip()
    item_url = str(payload.get("itemUrl", "")).strip()
    price_raw = str(payload.get("price", "")).strip().replace(",", ".")
    currency = str(payload.get("currency", "TON")).strip()

    if not title or len(title) > 80:
        raise ValueError("Укажи название подарка (до 80 символов).")
    if len(item_url) > 500:
        raise ValueError("Ссылка слишком длинная.")
    from urllib.parse import urlparse
    parsed = urlparse(item_url)
    if parsed.scheme != "https" or parsed.hostname not in {"t.me", "telegram.me"}:
        raise ValueError("Укажи действующую HTTPS-ссылку на Telegram NFT.")
    try:
        price = Decimal(price_raw)
    except (InvalidOperation, ValueError):
        raise ValueError("Укажи корректную цену.")
    if not price.is_finite() or price <= 0 or price > Decimal("1000000000"):
        raise ValueError("Цена должна быть больше нуля.")
    if currency not in {"TON", "Stars"}:
        raise ValueError("Неизвестная валюта.")

    # Нормализуем представление цены, не теряя точность Decimal.
    price_text = format(price.normalize(), "f")
    return title, item_url, price_text, currency


async def miniapp_index(request):
    if not WEBAPP_INDEX.is_file():
        return web.Response(
            text="Mini App page not found. Put index.html next to main.py.",
            status=500,
            content_type="text/plain",
        )
    return web.FileResponse(WEBAPP_INDEX)


async def miniapp_health(request):
    return web.json_response({"ok": True, "service": "telegram-mini-app"})


async def miniapp_prepare(request):
    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            raise ValueError("Некорректный запрос.")

        init_data = str(payload.get("initData", ""))
        user, user_id = validate_telegram_init_data(init_data, BOT_TOKEN)
        title, item_url, price, currency = validate_offer_payload(payload)

        safe_title = html.escape(title)
        safe_url = html.escape(item_url, quote=True)
        currency_label = "TON" if currency == "TON" else "Stars"
        message_text = (
            f"📦 <b>NFT-оффер</b>\n\n"
            f"Подарок: <a href=\"{safe_url}\">{safe_title}</a>\n"
            f"Цена: <b>{html.escape(price)} {currency_label}</b>\n\n"
            f"Оффер создан через Mini App. Условия передачи и оплаты "
            f"должны быть согласованы сторонами отдельно."
        )

        prepared_result = {
            "type": "article",
            "id": uuid.uuid4().hex,
            "title": f"NFT-оффер: {title[:50]}",
            "description": f"{price} {currency_label}",
            "input_message_content": {
                "message_text": message_text,
                "parse_mode": "HTML",
                "link_preview_options": {
                    "is_disabled": False,
                    "show_above_text": True,
                    "url": item_url,
                },
            },
        }

        # Bot API savePreparedInlineMessage is called with the same bot whose
        # token is used to validate WebApp initData.
        api_url = f"https://api.telegram.org/bot{BOT_TOKEN}/savePreparedInlineMessage"
        api_payload = {
            "user_id": user_id,
            "result": prepared_result,
            "allow_user_chats": True,
            "allow_bot_chats": False,
            "allow_group_chats": True,
            "allow_channel_chats": True,
        }

        timeout = aiohttp.ClientTimeout(total=20)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(api_url, json=api_payload) as response:
                try:
                    telegram_data = await response.json(content_type=None)
                except Exception:
                    telegram_data = {}

        if not telegram_data.get("ok"):
            description = str(telegram_data.get("description", "Telegram API error"))
            logger.error("savePreparedInlineMessage failed: %s", description)
            return web.json_response(
                {"ok": False, "error": f"Telegram не смог подготовить сообщение: {description}"},
                status=502,
            )

        result = telegram_data.get("result") or {}
        prepared_message_id = result.get("id")
        if not prepared_message_id:
            logger.error("savePreparedInlineMessage returned no prepared message id")
            return web.json_response(
                {"ok": False, "error": "Telegram не вернул идентификатор подготовленного сообщения."},
                status=502,
            )

        logger.info(
            "Prepared inline message created for Telegram user_id=%s",
            user_id,
        )
        return web.json_response({
            "ok": True,
            "prepared_message_id": prepared_message_id,
        })

    except ValueError as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=400)
    except Exception:
        logger.exception("Mini App /api/prepare failed")
        return web.json_response(
            {"ok": False, "error": "Внутренняя ошибка сервера. Проверь логи Bothost."},
            status=500,
        )


async def miniapp_static(request):
    # Only serve files located inside the project directory.
    relative = request.match_info.get("path", "")
    target = (BASE_DIR / relative).resolve()
    if BASE_DIR.resolve() not in target.parents or not target.is_file():
        raise web.HTTPNotFound()
    return web.FileResponse(target)


def create_web_app():
    app = web.Application(client_max_size=64 * 1024)
    app.router.add_get("/", miniapp_index)
    app.router.add_get("/health", miniapp_health)
    app.router.add_post("/api/prepare", miniapp_prepare)
    app.router.add_get("/{path:.*}", miniapp_static)
    return app


async def run_web_server():
    app = create_web_app()
    runner = web.AppRunner(app, access_log=logger)
    await runner.setup()
    site = web.TCPSite(runner, WEBAPP_HOST, WEBAPP_PORT)
    await site.start()
    logger.info("Mini App HTTP server listening on %s:%s", WEBAPP_HOST, WEBAPP_PORT)
    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()


async def main():
    await asyncio.to_thread(db.init_db)
    allowed = ["business_message", "callback_query", "message", "inline_query"]
    await asyncio.gather(
        run_web_server(),
        dp.start_polling(bot, allowed_updates=allowed),
        helper_dp.start_polling(helper_bot, allowed_updates=allowed)
    )

if __name__ == "__main__":
    asyncio.run(main())
