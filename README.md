# HR AI — Приложение + Браузерное расширение

Простой и понятный сервис для автоматизации скрининга резюме и подготовки сопроводительных писем для ЛПР / нанимающих менеджеров.

## Стек
- **Backend API:** Python 3.12 + FastAPI + SQLAlchemy
- **База данных:** PostgreSQL
- **ИИ:** DogAI (`https://api.dogai.ru/v1`, модели `deepseek-chat` / `gpt-4o`)
- **Веб-приложение:** Vue 3 + Vite (RU / EN)
- **Расширение для браузера:** Vue 3 + Vite, Manifest V3 (работает прямо на `hh.ru`)

## Структура проекта
```text
Practice/
├── backend/       # FastAPI, модели PostgreSQL, клиент DogAI, интеграция с hh.ru
├── frontend/      # Веб-приложение на Vue.js (вакансии, шаблоны, кандидаты, письма ЛПР)
├── extension/     # Браузерное расширение на Vue.js (парсинг hh.ru и оценка в 1 клик)
└── docker-compose.yml
```

## Быстрый запуск

### 1. База данных PostgreSQL
Если локальный PostgreSQL уже запущен — укажите свои логин/пароль/порт в `backend/.env` (`DATABASE_URL`). База `hrai` и таблицы создадутся автоматически при старте API.
Либо поднимите PostgreSQL через Docker:
```powershell
docker compose up -d
```

### 2. Backend (FastAPI + DogAI)
Откройте `backend/.env` и вставьте ключ **DogAI** в `DOGAI_API_KEY` (без ключа включится демо-режим для проверки интерфейса).
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```
Swagger-документация будет доступна по адресу: `http://localhost:8000/docs`

### 3. Веб-приложение (Vue.js)
```powershell
cd frontend
npm install
npm run dev
```
Откройте `http://localhost:5173`.

### 4. Расширение для браузера (Vue.js)
Папка `extension/dist` уже собрана (для пересборки выполните `cd extension && npm install && npm run build`).
1. Откройте в Chrome / Edge / Яндекс Браузере `chrome://extensions`
2. Включите **Режим разработчика**
3. Нажмите **Загрузить распакованное расширение** и выберите папку `extension/dist`
4. Откройте любую вакансию, резюме или список откликов на `hh.ru` и нажмите на иконку **HR AI**

## Работа с hh.ru (с ключами API и без них)
- **Без ключей `dev.hh.ru` (работает сразу):**
  - В расширении браузера откройте страницу вакансии `hh.ru/vacancy/...` и нажмите **«+ Импортировать вакансию с открытой вкладки»**, а на странице резюме или откликов — оцените кандидата в 1 клик.
  - В веб-приложении нажмите **«Вставить текст (без API)»** — скопированный текст вакансии автоматически разложится по полям формы.
- **По официальному API `hh.ru` (OAuth2):**
  - Укажите `HH_CLIENT_ID` и `HH_CLIENT_SECRET` (или готовый `HH_ACCESS_TOKEN`) в `backend/.env` — в шапке веб-приложения появится кнопка **«Войти через hh.ru»** для автоподгрузки откликов (`topic_id`), смены статусов и отправки сообщений в чат.
