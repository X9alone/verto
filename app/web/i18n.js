/* Verto frontend localization: Russian (default) / English. */
(() => {
  const LANG_KEY = "verto_lang";

  // Exact Russian -> English strings. Covers static markup and messages that
  // app.js builds at runtime.
  const DICT = {
    // ---------- document ----------
    "Verto — стримы в вертикальные клипы": "Verto — streams into vertical clips",
    "Verto режет длинный стрим на вертикальные клипы с точными субтитрами и умным кадрированием по лицам. Локально, на вашей видеокарте.":
      "Verto cuts a long stream into vertical clips with accurate subtitles and smart face-aware cropping. Locally, on your GPU.",

    // ---------- navigation / top bar ----------
    "Разделы": "Sections",
    "Язык интерфейса / Interface language": "Interface language",
    "Язык интерфейса": "Interface language",
    "Новый проект": "New project",
    "Очередь": "Queue",
    "Библиотека": "Library",
    "AI-тренды": "AI trends",
    "Настройки": "Settings",
    "Облако…": "Cloud…",
    "диск…": "disk…",
    "Облако": "Cloud",
    "Обновить": "Refresh",
    "Папка": "Folder",
    "Ссылка на стрим, и через пару минут готовые Shorts":
      "Paste a stream link and get ready Shorts in minutes",
    "Прогресс обработки в реальном времени": "Real-time processing progress",
    "Готовые вертикальные клипы с субтитрами": "Ready vertical clips with subtitles",
    "Что сейчас заходит в YouTube Shorts и что выкладывать":
      "What's trending on YouTube Shorts and what to post",
    "Соберём свежие Shorts из 40 ниш или найдём самое популярное за неделю по твоей теме, посчитаем каналы и просмотры, подберём длинные ролики для нарезки, а локальная модель напишет разбор и план публикаций.":
      "We'll collect fresh Shorts from 40 niches or find the most popular videos of the week on your topic, count channels and views, select long videos to cut, and have the local model write the breakdown and posting plan.",
    "Ключевые слова или тема": "Keywords or topic",
    "Например: Fortnite, Minecraft, CS2": "For example: Fortnite, Minecraft, CS2",
    "Пусто — общие тренды. С темой — самые популярные ролики и стримы за последнюю неделю.":
      "Leave empty for general trends. With a topic — the most popular videos and streams of the last week.",
    "Модели, качество, облако, YouTube и AI": "Models, quality, cloud, YouTube and AI",

    // ---------- new project ----------
    "нарезать": "cut",
    "стрим на": "a stream into",
    "Вставь ссылку на YouTube. Приложение скачает видео, распознает речь, найдёт осмысленные моменты от 20 до 30 секунд, добавит анимированные субтитры, кадрирует под 9:16 и сохранит в облако.":
      "Paste a YouTube link. The app downloads the video, transcribes speech, finds meaningful moments of 20 to 30 seconds, adds animated subtitles, crops to 9:16 and saves to the cloud.",
    "https://www.youtube.com/watch?v=… или ссылка на стрим":
      "https://www.youtube.com/watch?v=… or a stream link",
    "Нарезать": "Cut",
    "или перетащи видеофайл сюда": "or drop a video file here",
    "Загрузка…": "Uploading…",
    "локальный рендер": "local render",
    "без водяных знаков": "no watermarks",
    "Параметры нарезки": "Clip settings",
    "можно менять для каждого проекта": "can be changed for each project",
    "Количество клипов": "Number of clips",
    "Авто (по длине видео)": "Auto (by video length)",
    "3 клипа": "3 clips",
    "5 клипов": "5 clips",
    "10 клипов": "10 clips",
    "20 клипов": "20 clips",
    "30 клипов": "30 clips",
    "50 клипов": "50 clips",
    "Длина фрагмента": "Clip length",
    "15-25 сек": "15-25 sec",
    "18-32 сек (рекомендуется)": "18-32 sec (recommended)",
    "20-30 сек": "20-30 sec",
    "25-40 сек": "25-40 sec",
    "30-60 сек": "30-60 sec",
    "Качество": "Quality",
    "720×1280 (быстрее)": "720×1280 (faster)",
    "Кадрирование": "Cropping",
    "Умное (по лицам)": "Smart (face tracking)",
    "По центру": "Center",
    "Размытый фон": "Blurred background",
    "Полный кадр (размытые края)": "Full frame (blurred edges)",
    "Язык речи": "Speech language",
    "Определить автоматически": "Detect automatically",
    "Русский": "Russian",
    "Английский": "English",
    "Украинский": "Ukrainian",
    "Казахский": "Kazakh",
    "Немецкий": "German",
    "Испанский": "Spanish",
    "Модель распознавания": "Recognition model",
    "large-v3-turbo (быстро и точно)": "large-v3-turbo (fast and accurate)",
    "large-v3 (максимум точности)": "large-v3 (maximum accuracy)",
    "medium (легче)": "medium (lighter)",
    "small (слабое железо)": "small (weak hardware)",
    "base (512 МБ RAM)": "base (512 MB RAM)",
    "tiny (минимум памяти)": "tiny (minimum memory)",
    "AI-ранжирование моментов (Ollama)": "AI moment ranking (Ollama)",
    "Заголовок-хук вверху": "Hook title on top",
    "Стиль субтитров": "Subtitle style",
    "слова подсвечиваются в такт речи": "words highlight in sync with speech",
    "ЭТО": "THIS",
    "РАБОТАЕТ": "WORKS",
    "вот": "here's",
    "главный": "the main",
    "секрет": "secret",
    "Композиция кадра": "Frame composition",
    "вебка стримера + игра, как в референсе": "streamer cam + gameplay, like the reference",
    "Авто": "Auto",
    "найти вебку": "find cam",
    "В углу": "Corner",
    "игра на весь кадр": "gameplay full frame",
    "Сплит": "Split",
    "лицо сверху": "face on top",
    "Выкл": "Off",
    "обычное кадрирование": "regular cropping",
    "Угол вебки": "Cam corner",
    "Размер вебки": "Cam size",
    "Высота лица": "Face height",
    "игра": "game",
    "лицо": "face",
    "вебка найдётся автоматически": "the cam will be found automatically",
    "Слева сверху": "Top left",
    "Справа сверху": "Top right",
    "Слева снизу": "Bottom left",
    "Справа снизу": "Bottom right",
    "Шрифт и эффекты": "Font and effects",
    "цвета, обводка, подложка и анимация": "colors, outline, box and animation",
    "Шрифт": "Font",
    "Насыщенность": "Weight",
    "Анимация слов": "Word animation",
    "Поп": "Pop",
    "Пружина": "Spring",
    "Проявление": "Reveal",
    "Мягкое появление": "Soft fade",
    "Караоке": "Karaoke",
    "Без анимации": "No animation",
    "Максимум слов": "Max words",
    "Размер": "Size",
    "Межбуквенное": "Letter spacing",
    "Обводка": "Outline",
    "Тень": "Shadow",
    "Свечение": "Glow",
    "Отступ снизу": "Bottom margin",
    "Текст": "Text",
    "Акцент": "Accent",
    "Подложка": "Box",
    "Подложка под текст": "Text box",
    "КАПСОМ": "UPPERCASE",
    "Прозрачность": "Opacity",
    "Отступ в подложке": "Box padding",
    "живой предпросмотр стиля": "live style preview",
    "Последние проекты": "Recent projects",
    "нажми, чтобы открыть клипы": "click to open clips",
    "Пока пусто. Запусти первый проект.": "Empty for now. Start your first project.",
    "Очередь пуста": "Queue is empty",
    "Все проекты": "All projects",
    "В облако": "To cloud",
    "Клипов пока нет": "No clips yet",
    "Поиск по тексту или заголовку…": "Search text or title…",

    // ---------- trends ----------
    "YouTube Shorts · локальный ИИ": "YouTube Shorts · local AI",
    "Что заходит": "What's trending",
    "прямо сейчас": "right now",
    "Соберём свежие Shorts из 40 ниш, посчитаем темы, каналы и просмотры, подберём длинные ролики для нарезки, а локальная модель напишет разбор и план публикаций.":
      "We'll collect fresh Shorts from 40 niches, count topics, channels and views, pick long videos for cutting, and a local model will write the analysis and posting plan.",
    "Анализировать Shorts": "Analyze Shorts",
    "Отменить": "Cancel",
    "Данные: публичная выдача YouTube · модель:": "Data: public YouTube search · model:",
    "локальная": "local",
    "Shorts собрано": "Shorts collected",
    "ниш": "niches",
    "каналов": "channels",
    "видео для нарезки": "videos to cut",
    "Собираем данные…": "Collecting data…",
    "Отчёта пока нет": "No report yet",
    "Нажми «Анализировать Shorts» или впиши тему — соберём актуальную выдачу и покажем, какие темы и каналы растут.":
      "Click “Analyze Shorts” or enter a topic — we'll collect the latest results and show which topics and channels are growing.",
    "Что происходит": "What's happening",
    "Темы в топе": "Top topics",
    "по свежим Shorts": "by fresh Shorts",
    "Ютуберы, которые набирают": "Creators gaining traction",
    "Видео для нарезки": "Videos to cut",
    "Длинные ролики по горячим темам. Нажми «Взять в нарезку» — ссылка подставится в новый проект, а скачивание и рендер пойдут локально.":
      "Long videos on hot topics. Click “Take for cutting” — the link will be inserted into a new project, and download and render will run locally.",
    "Разбор и идеи": "Analysis and ideas",
    "от локальной модели": "from the local model",
    "Свежие хиты": "Fresh hits",
    "кликабельны": "clickable",

    // ---------- settings: processing ----------
    "Обработка": "Processing",
    "Модель Whisper": "Whisper model",
    "Устройство": "Device",
    "Видеокарта": "GPU",
    "Процессор": "CPU",
    "Точность": "Precision",
    "Кодек": "Codec",
    "Авто (NVENC если есть)": "Auto (NVENC if available)",
    "x264 (качество)": "x264 (quality)",
    "NVENC (скорость)": "NVENC (speed)",
    "Удалять исходное видео после нарезки": "Delete the source video after cutting",
    "Нормализация громкости": "Loudness normalization",
    "Рабочая папка": "Working folder",

    // ---------- settings: cloud ----------
    "Хранилище": "Storage",
    "не выбрано": "not selected",
    "Папка в облаке": "Cloud folder",
    "Автоматически загружать клипы в облако": "Automatically upload clips to the cloud",
    "Удалять локальную копию после загрузки": "Delete the local copy after upload",
    "Обновить список": "Refresh list",
    "Проверить": "Check",
    "Настроить облако": "Set up cloud",
    "rclone не настроен": "rclone is not configured",
    "Без облака клипы остаются в папке библиотеки на диске. Настроить можно в один клик: откроется окно rclone, выбери провайдера и войди в аккаунт.":
      "Without the cloud, clips stay in the library folder on disk. You can set it up in one click: the rclone window opens, choose a provider and sign in.",
    "Загрузить все клипы в облако": "Upload all clips to the cloud",

    // ---------- settings: youtube ----------
    "автопубликация клипов": "clip auto-publishing",
    "Канал не подключён": "Channel not connected",
    "Подключи аккаунт, чтобы публиковать клипы": "Connect an account to publish clips",
    "Подключить канал": "Connect channel",
    "Отключить": "Disconnect",
    "Сохранить ключи": "Save keys",
    "Загрузить client_secret.json": "Upload client_secret.json",
    "Скрыть": "Hide",
    "Открыть Google Cloud": "Open Google Cloud",
    "Включить YouTube Data API v3": "Enable YouTube Data API v3",
    "Создай OAuth-клиент типа «Веб-приложение» в Google Cloud, включи YouTube Data API v3 и добавь этот Redirect URI. Ключи хранятся только на этом компьютере.":
      "Create an OAuth client of type “Web application” in Google Cloud, enable YouTube Data API v3 and add this Redirect URI. Keys are stored only on this computer.",
    "Доступ": "Visibility",
    "Публичное": "Public",
    "По ссылке": "Unlisted",
    "Приватное": "Private",
    "Категория": "Category",
    "Развлечения": "Entertainment",
    "Игры": "Gaming",
    "Юмор": "Comedy",
    "Люди и блоги": "People & Blogs",
    "Музыка": "Music",
    "Образование": "Education",
    "Наука и техника": "Science & Technology",
    "Спорт": "Sports",
    "Хобби и стиль": "Howto & Style",
    "Новости и политика": "News & Politics",
    "Животные": "Pets & Animals",
    "Путешествия": "Travel & Events",
    "Авто и транспорт": "Autos & Vehicles",
    "Кино и анимация": "Film & Animation",
    "Некоммерческие": "Nonprofits & Activism",
    "Язык YouTube": "YouTube language",
    "English (выше доход)": "English (higher revenue)",
    "Теги": "Tags",
    "Суффикс заголовка": "Title suffix",
    "Описание": "Description",
    "Описание под видео": "Video description",
    "Уведомлять подписчиков": "Notify subscribers",
    "Сделано для детей": "Made for kids",
    "Загрузить все клипы": "Upload all clips",
    "Ключи OAuth": "OAuth keys",
    "Загрузка идёт через официальный YouTube Data API в фоне, по одному ролику. Дневная квота — примерно 6 публикаций. Нажми на иконку YouTube у клипа, чтобы выгрузить его вручную.":
      "Uploads go through the official YouTube Data API in the background, one video at a time. The daily quota is about 6 uploads. Click the YouTube icon on a clip to upload it manually.",

    // ---------- settings: AI ----------
    "-ранжирование": "-ranking",
    "локальная модель через Ollama": "local model via Ollama",
    "Модель Ollama": "Ollama model",
    "Адрес Ollama": "Ollama address",
    "Использовать LLM для выбора лучших моментов": "Use LLM to pick the best moments",
    "AI пишет описание и теги к каждому клипу": "AI writes a description and tags for each clip",
    "не проверено": "not checked",
    "Система": "System",
    "Описание и теги для YouTube": "YouTube description and tags",
    "Язык описания и тегов": "Description and tags language",
    "Как в настройках": "Same as settings",
    "Теги через запятую": "Tags separated by commas",
    "Сгенерировать ИИ": "Generate with AI",
    "Сохранить": "Save",
    "Скачать": "Download",
    "На YouTube": "On YouTube",
    "Удалить": "Delete",
    "Закрыть": "Close",
    "Заголовок клипа": "Clip title",
    "ИИ напишет автоматически…": "AI will write it automatically…",
    "shorts, нарезка, стрим": "shorts, cutting, stream",
    "shorts, стрим, …": "shorts, stream, …",

    // ---------- runtime (app.js) ----------
    "только что": "just now",
    "Гостевой режим: можно смотреть библиотеку и AI-тренды. Запуск рендера, настройки, облако и YouTube недоступны.":
      "Guest mode: you can browse the library and AI trends. Rendering, settings, cloud and YouTube are unavailable.",
    "Подготовка": "Preparing",
    "Скачивание": "Downloading",
    "Распознавание речи": "Speech recognition",
    "Анализ звука": "Audio analysis",
    "Поиск лучших моментов": "Finding the best moments",
    "Рендер клипов": "Rendering clips",
    "Завершение": "Finishing",
    "Готово": "Done",
    "в очереди": "queued",
    "работает": "running",
    "готово": "done",
    "ошибка": "error",
    "отменено": "canceled",
    "новый": "new",
    "скачивание": "downloading",
    "распознавание": "transcribing",
    "анализ": "analyzing",
    "рендер": "rendering",
    "Без облака": "No cloud",
    "Без названия": "Untitled",
    "Очередь пуста. Запусти нарезку на вкладке «Новый проект».":
      "Queue is empty. Start cutting on the “New project” tab.",
    "Лог": "Log",
    "Продолжить": "Resume",
    "Пересобрать": "Rebuild",
    "Удалить из очереди": "Remove from queue",
    "Задача отменяется…": "Canceling the job…",
    "Продолжаем: скачанное и расшифровка сохранятся":
      "Resuming: the download and transcript will be kept",
    "Задача поставлена в очередь": "Job queued",
    "Удалить задачу из очереди? Готовые клипы и проект останутся.":
      "Remove the job from the queue? Finished clips and the project will stay.",
    "Удалено из очереди": "Removed from queue",
    "Проект": "Project",
    "Ошибка": "Error",
    "Работаем…": "Working…",
    "Не удалось собрать отчёт": "Could not build the report",
    "Проверь интернет и попробуй ещё раз.": "Check your connection and try again.",
    "Анализ отменён": "Analysis canceled",
    "Данные не потеряны — можно запустить анализ заново в любой момент.":
      "No data lost — you can restart the analysis anytime.",
    "Тем пока мало": "Not enough topics yet",
    "Не удалось определить каналы": "Could not detect channels",
    "Пока нет свежих хитов": "No fresh hits yet",
    "пока нет подборки": "no selection yet",
    "Взять в нарезку": "Take for cutting",
    "Подборка появится после нового анализа": "The selection will appear after a new analysis",
    "автоматический": "automatic",
    "Клипов пока нет. Запусти нарезку, готовые фрагменты появятся здесь.":
      "No clips yet. Start cutting and finished fragments will appear here.",
    "Опубликовано на YouTube": "Published on YouTube",
    "неизвестно": "unknown",
    "Не опубликовано на YouTube": "Not published on YouTube",
    "В облаке": "In the cloud",
    "Локально": "Local",
    "Фрагмент": "Clip",
    "Загрузить в облако": "Upload to the cloud",
    "Удалить этот клип?": "Delete this clip?",
    "Клип удалён": "Clip deleted",
    "Загружено в облако": "Uploaded to the cloud",
    "Клип в очереди на YouTube": "Clip queued on YouTube",
    "▶ на YouTube": "▶ on YouTube",
    "▶ в очереди": "▶ queued",
    "▶ ошибка YouTube": "▶ YouTube error",
    "☁ в облаке": "☁ in the cloud",
    "на диске": "on disk",
    "Нет текста": "No text",
    "Описание и теги сохранены": "Description and tags saved",
    "ИИ обновил описание и теги": "AI updated the description and tags",
    "Открыть на YouTube": "Open on YouTube",
    "Удалить клип?": "Delete the clip?",
    "Название сохранено": "Title saved",
    "подписчиков": "subscribers",
    "видео": "videos",
    "Канал подключён": "Channel connected",
    "Ключи сохранены — осталось войти в Google": "Keys saved — now sign in to Google",
    "Переподключить": "Reconnect",
    "Ключи OAuth не заданы — публикация выключена": "OAuth keys are not set — publishing is off",
    " · публикация по кнопке": " · publish with a button",
    "Сначала подключи канал": "Connect the channel first",
    "папка": "folder",
    "Ollama доступна · модели: ": "Ollama is available · models: ",
    "Ollama не найдена. AI-ранжирование будет отключено (нарезка продолжит работать на эвристике).":
      "Ollama not found. AI ranking will be disabled (cutting will continue with heuristics).",
    "нет": "none",
    "есть": "yes",
    "не настроены": "not configured",
    "не найдена": "not found",
    "Сохранено": "Saved",
    "лицо сверху, игра снизу — как в референсе":
      "face on top, game below — like the reference",
    "вебка найдётся автоматически и встанет в свой угол":
      "the cam will be found automatically and placed in its corner",
    "обычное кадрирование без вебки": "regular cropping without the cam",
    "игра на весь кадр, вебка поверх в углу":
      "gameplay full frame, cam on top in the corner",
    "Проект запущен, следи за прогрессом": "Project started, follow the progress",
    "Файл загружен, запускаем…": "File uploaded, starting…",
    "Не удалось загрузить файл": "Could not upload the file",
    "Ошибка загрузки файла": "File upload error",
    "Собираем Shorts и готовим отчёт…": "Collecting Shorts and preparing the report…",
    "Останавливаем анализ…": "Stopping the analysis…",
    "Ссылка подставлена — проверь параметры и нажми «Нарезать»":
      "Link inserted — check the settings and click “Cut”",
    "Вставь ссылку на видео": "Paste a video link",
    "Ссылка должна начинаться с http:// или https://":
      "The link must start with http:// or https://",
    "Обновлено": "Refreshed",
    "Синхронизация с облаком…": "Syncing with the cloud…",
    "Список облаков обновлён": "Cloud list refreshed",
    "Проверяем…": "Checking…",
    "Открыто окно настройки": "Setup window opened",
    "Сначала сохрани Client ID и Client Secret": "Save Client ID and Client Secret first",
    "Войди в Google и разреши доступ к каналу":
      "Sign in to Google and grant channel access",
    "Отключить канал YouTube? Автопубликация перестанет работать.":
      "Disconnect the YouTube channel? Auto-publishing will stop.",
    "Канал отключён": "Channel disconnected",
    "Заполни Client ID и Client Secret": "Fill in Client ID and Client Secret",
    "Ключи сохранены": "Keys saved",
    "Ключи из файла сохранены": "Keys from the file saved",
    "Нет клипов для загрузки": "No clips to upload",
    "Shorts собрано": "Shorts collected",
    "В очереди на YouTube": "Queued on YouTube",
    "клип": "clip",
    "локальная модель": "local model",
    "Свободно на диске": "Free on disk",
    "ГБ": "GB",
    "Облака rclone": "rclone clouds",
    "Собрано": "Collected",
    "свежих": "fresh",
    "разбор:": "breakdown:",
    "отчёт:": "report:",
  };

  // Regex rules for strings with numbers or user data inside.
  const RULES = [
    [/^(\d+) мин назад$/, "$1 min ago"],
    [/^(\d+) ч назад$/, "$1 h ago"],
    [/^(\d+) дн назад$/, "$1 d ago"],
    [/^Собираем Shorts: (\d+)\/(\d+) запросов · (\d+) роликов$/,
      "Collecting Shorts: $1/$2 queries · $3 videos"],
    [/^Собираем Shorts: (\d+)\/(\d+) запросов$/, "Collecting Shorts: $1/$2 queries"],
    [/^Публикуется: клип · (\d+)%$/, "Publishing: clip · $1%"],
    [/^Свободно (.+) ГБ$/, "Free $1 GB"],
    [/^Загрузка (.+)% · (.+) ГБ$/, "Uploading $1% · $2 GB"],
    [/^(\d+) клипов$/, "$1 clips"],
    [/^(\d+) клип(?:а)?$/, "$1 clips"],
    [/^(\d+) ролик(?:ов|а)? · можно скачать$/, "$1 videos · ready to download"],
    [/^(\d+) ролик\(а\) · (.+) просмотров$/, "$1 videos · $2 views"],
    [/^(\d+) каналов в выборке$/, "$1 channels in the sample"],
    [/^(\d+) свежих · (.+) просмотров$/, "$1 fresh · $2 views"],
    [/^(\d+) ролик(?:а)? · (.+) просмотров$/, "$1 videos · $2 views"],
    [/^Публикуется: (.+)$/, "Publishing: $1"],
    [/^В очереди на YouTube: (.+)$/, "Queued on YouTube: $1"],
    [/^Ошибка YouTube: (.+)$/, "YouTube error: $1"],
    [/^▶ публикуется (\d+)%$/, "▶ publishing $1%"],
    [/^Ошибка: (.+)$/, "Error: $1"],
    [/^Облако: (.+)$/, "Cloud: $1"],
    [/^Не сохранилось: (.+)$/, "Not saved: $1"],
    [/^ИИ: (.+)$/, "AI: $1"],
    [/^Не удалось запустить анализ: (.+)$/, "Could not start the analysis: $1"],
    [/^Загружено: (\d+), ошибок: (\d+)$/, "Uploaded: $1, errors: $2"],
    [/^В очередь добавлено: (\d+)$/, "Added to queue: $1"],
    [/^Канал «(.+)» готов(.*)$/, "Channel “$1” is ready$2"],
    [/^(\d+) подписчиков$/, "$1 subscribers"],
    [/^(\d+) видео$/, "$1 videos"],
    [/^(\d+) каналов$/, "$1 channels"],
    [/^(\d+) ниш$/, "$1 niches"],
    [/^(\d+) свежих$/, "$1 fresh"],
    [/^(\d+) Shorts$/, "$1 Shorts"],
    [/^Ищем по теме: (.+) · последняя неделя$/, "Searching for: $1 · last week"],
    [/^тема: (.+) · (\d+) дн\.$/, "topic: $1 · $2 days"],
  ];

  let lang = "ru";
  try {
    const saved = localStorage.getItem(LANG_KEY);
    if (saved === "en" || saved === "ru") lang = saved;
  } catch (e) {}
  let en = lang === "en";

  function translateString(value) {
    if (!en || typeof value !== "string" || !value) return value;
    const exact = DICT[value];
    if (exact != null) return exact;
    const trimmed = value.trim();
    if (trimmed !== value) {
      const hit = DICT[trimmed];
      if (hit != null) return value.replace(trimmed, hit);
    }
    for (const [re, rep] of RULES) {
      if (re.test(trimmed)) return trimmed.replace(re, rep);
    }
    return value;
  }

  // Translate a DOM subtree (text nodes and a few user-facing attributes).
  function translateDom(root = document) {
    if (!en || !root) return;
    const skip = (node) => {
      const p = node.parentNode;
      if (!p || !p.nodeName) return true;
      if (/^(SCRIPT|STYLE|TEXTAREA|CODE|PRE)$/.test(p.nodeName)) return true;
      if (p.closest && p.closest("[data-no-i18n]")) return true;
      return false;
    };
    const visitText = (node) => {
      if (skip(node)) return;
      const v = node.nodeValue;
      if (!v || !v.trim()) return;
      const next = translateString(v);
      if (next !== v) node.nodeValue = next;
    };
    if (root.nodeType === 3) {
      visitText(root);
      return;
    }
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    nodes.forEach(visitText);
    const attrs = ["placeholder", "title", "aria-label"];
    const els = root.querySelectorAll ? root.querySelectorAll("[placeholder],[title],[aria-label]") : [];
    els.forEach((el) => {
      if (el.closest && el.closest("[data-no-i18n]")) return;
      for (const attr of attrs) {
        const v = el.getAttribute(attr);
        if (v && v.trim()) {
          const next = translateString(v);
          if (next !== v) el.setAttribute(attr, next);
        }
      }
    });
  }

  function applyStaticDocument() {
    if (!en) return;
    document.documentElement.lang = "en";
    const title = DICT["Verto — стримы в вертикальные клипы"];
    if (title) document.title = title;
    const meta = document.querySelector('meta[name="description"]');
    if (meta) {
      const d = DICT["Verto режет длинный стрим на вертикальные клипы с точными субтитрами и умным кадрированием по лицам. Локально, на вашей видеокарте."];
      if (d) meta.setAttribute("content", d);
    }
  }

  // app.js talks to the backend with the same language, so the switch also
  // updates the server setting. Failure is non-fatal (e.g. offline).
  async function setLanguage(next) {
    try { localStorage.setItem(LANG_KEY, next); } catch (e) {}
    try {
      await fetch("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ app_language: next }),
      });
    } catch (e) {}
    location.reload();
  }

  function t(ru, enText) {
    if (enText != null) return en ? enText : ru;
    return translateString(ru);
  }

  window.VERTO_I18N = {
    get lang() { return lang; },
    get en() { return en; },
    t,
    translateString,
    translateDom,
    setLanguage,
    dict: DICT,
    LANG_KEY,
  };

  // Browser dialogs bypass the DOM, so translate their text explicitly.
  const nativeConfirm = window.confirm.bind(window);
  window.confirm = (message) => nativeConfirm(translateString(message));

  function boot() {
    applyStaticDocument();
    translateDom(document.body);
    // Translate UI text that app.js injects later.
    const observer = new MutationObserver((mutations) => {
      for (const m of mutations) {
        if (m.type === "characterData") {
          translateDom(m.target);
        } else {
          m.addedNodes.forEach((node) => translateDom(node));
        }
      }
    });
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      characterData: true,
    });

    const select = document.getElementById("langSelect");
    if (select) {
      select.value = lang;
      select.addEventListener("change", () => setLanguage(select.value));
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
