import json
import os
import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from markdownify import markdownify as md

BASE_URL = "https://forum.majestic-rp.ru"

def load_config(config_path="config.json"):
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)

def get_html(url, page, is_first=False):
    try:
        print(f"Скачиваем: {url}")
        # Переходим на страницу
        page.goto(url)
        
        # Задержка 15 секунд только при самом первом заходе, чтобы пройти капчу/проверку браузера и сохранить куки
        if is_first:
            print("Первый запуск: ожидаем 15 секунд для прохождения защиты...")
            page.wait_for_timeout(15000)
        else:
            # Для остальных страниц защита уже пройдена, просто даем полторы секунды на доп. рендер
            page.wait_for_timeout(1500)
        
        content = page.content()
        
        if "vddosw3data.js" in content or "just a moment" in content.lower():
            print(f"ВНИМАНИЕ! Попытка обхода не удалась (защита осталась). Сохраняю debug.html")
            with open("debug.html", "w", encoding="utf-8") as f:
                f.write(content)

        return content
    except Exception as e:
        print(f"Ошибка при получении {url}: {e}")
        return None

def parse_section(html, category):
    """Парсит страницу раздела форума и собирает ссылки на темы."""
    threads = []
    soup = BeautifulSoup(html, "html.parser")
    
    # В XenForo темы обычно лежат в элементах structItem
    # Ищем заголовки тем
    title_elements = soup.select(".structItem-title a[data-xf-init='preview-tooltip']")
    if not title_elements:
        # Резервный вариант поиска
        title_elements = soup.select(".structItem-title a")
        
    if not title_elements:
        print(f"[{category}] Не найдено ни одной темы. Сохраняю debug_section.html")
        with open("debug_section.html", "w", encoding="utf-8") as f:
            f.write(html)

        
    for el in title_elements:
        title = el.get_text(strip=True)
        href = el.get("href")
        if href:
            full_url = urljoin(BASE_URL, href)
            threads.append({
                "title": title,
                "url": full_url,
                "category": category
            })
            
    return threads

def parse_thread(html):
    """Достает текст первого сообщения из темы."""
    soup = BeautifulSoup(html, "html.parser")
    
    # XenForo: контент первого сообщения.
    # Ищем первое сообщение на странице (bbWrapper внутри message-content)
    first_post = soup.select(".message-content .bbWrapper")
    
    if not first_post:
        return None
        
    # Преобразуем HTML первого сообщения обратно в строку
    post_html = str(first_post[0])
    return post_html

def clean_filename(filename):
    """Очищает имя файла от недопустимых символов."""
    return re.sub(r'[\\/*?:"<>|]', "", filename).strip()

def save_markdown(html_content, title, url, category):
    """Конвертирует в MD и сохраняет с нужными метаданными."""
    if not html_content:
        print(f"Нет контента для сохранения: {title}")
        return
        
    # Создаем папку, если ее нет
    os.makedirs(category, exist_ok=True)
    
    # Конвертируем HTML в Markdown
    markdown_text = md(html_content, heading_style="ATX").strip()
    
    # Формируем метаданные в начале файла
    # Избавляемся от лишних пробелов/пустых строк
    current_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    final_content = f"# {title}\n"
    final_content += f"**Источник:** {url}\n"
    final_content += f"**Дата парсинга:** {current_date}\n\n"
    final_content += "---\n\n"
    final_content += markdown_text
    
    filename = f"{clean_filename(title)}.md"
    filepath = os.path.join(category, filename)
    
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(final_content)
        
    print(f"Сохранено: {filepath}")

def main():
    config = load_config()
    all_threads = []
    
    with sync_playwright() as p:
        # Запускаем браузер с реалистичным user-agent
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
        page = context.new_page()
        
        is_first_request = True

        # 1. Собираем ссылки с разделов законов
        for section_url in config.get("laws_sections", []):
            html = get_html(section_url, page, is_first=is_first_request)
            is_first_request = False
            if html:
                all_threads.extend(parse_section(html, "laws"))
                
        # 2. Собираем ссылки с разделов правил
        for section_url in config.get("rules_sections", []):
            html = get_html(section_url, page, is_first=is_first_request)
            is_first_request = False
            if html:
                all_threads.extend(parse_section(html, "rules"))
                
        # 3. Добавляем кастомные треды
        for thread in config.get("custom_threads", []):
            all_threads.append(thread)
            
        # 4. Парсим каждый тред
        for thread in all_threads:
            html = get_html(thread["url"], page, is_first=is_first_request)
            is_first_request = False
            if html:
                post_html = parse_thread(html)
                save_markdown(post_html, thread["title"], thread["url"], thread["category"])
                
        browser.close()

if __name__ == "__main__":
    main()