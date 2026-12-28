"""Ukrainian table (see i18n.py). The keys are the English sentences of page.py and of the server's messages; placeholders {0}, {1}
are kept as they are. Counts are written as "Пропущено файлів: {0}" so that no sentence needs a Ukrainian plural ending.
tests/test_i18n.py checks that every key the page uses is here, that no key is stale, and that the placeholders agree.

Terms: схема (schema), політика (policy), зіставлення (mapping), пропозиція (proposal), метрики (metrics), журнал аудиту (audit
log), робоча папка (work folder), відкладені рядки (rows set aside), постачальник (provider: the program that proposes a mapping).
"""

UI = {
    "Sections": "Розділи",
    "Run||menu": "Запуск",
    " a file": " файлу",
    "Run a file": "Запуск файлу",
    "Review": "Перевірка",
    " mappings": " зіставлень",
    "Review mappings": "Перевірка зіставлень",
    " Settings": " Налаштування",
    "Settings": "Налаштування",
    "n/a": "н/д",
    "Cannot reach the review server. Check that “datapipe review” is still running in your terminal, then try again. Nothing you entered on this page has been lost.":
        "Не вдається зв’язатися із сервером перевірки. Переконайтеся, що “datapipe review” досі працює у вашому терміналі, і спробуйте ще раз. Усе, що ви ввели на цій сторінці, збережено.",
    "This page is no longer signed in (the review server was restarted, or the link was opened in another browser). Open the link printed by “datapipe review” again.":
        "Цю сторінку більше не авторизовано (сервер перевірки перезапустили або посилання відкрили в іншому браузері). Відкрийте посилання, яке виводить “datapipe review”, ще раз.",
    "The server refused this request because the page is out of date (the review server was restarted). Reload the page, then repeat your last step.":
        "Сервер відхилив запит, бо сторінка застаріла (сервер перевірки перезапустили). Перезавантажте сторінку й повторіть останній крок.",
    "Open this page with the address printed by “datapipe review” (127.0.0.1), not through another host name.":
        "Відкрийте цю сторінку за адресою, яку виводить “datapipe review” (127.0.0.1), а не через інше ім’я вузла.",
    "The review server hit an internal error. Look at the terminal where “datapipe review” runs; nothing was saved.":
        "Сервер перевірки зіткнувся з внутрішньою помилкою. Подивіться у термінал, де працює “datapipe review”; нічого не збережено.",
    "The note or selection is too large to send. Shorten the note and try again.":
        "Примітка або вибір завеликі для надсилання. Скоротіть примітку й спробуйте ще раз.",
    "The server answered with an error ({0}). Reload the page and try again.":
        "Сервер відповів помилкою ({0}). Перезавантажте сторінку й спробуйте ще раз.",
    "Pending review": "Очікує перевірки",
    "Approved": "Схвалено",
    "Rejected": "Відхилено",
    "Verified": "Підтверджено",
    "Needs your review": "Потребує вашої перевірки",
    "Rejected by verification": "Відхилено перевіркою",
    "Nothing left this machine (offline provider)": "Нічого не залишило цей комп’ютер (автономний постачальник)",
    "Column names and value shapes were sent to a model on this machine; nothing left it":
        "Назви стовпців і форми значень надіслано моделі на цьому комп’ютері; нічого не вийшло за його межі",
    "Column names and value shapes were sent to the LLM": "Назви стовпців і форми значень надіслано мовній моделі",
    "Column names, value shapes and a few sample values were sent to the LLM":
        "Назви стовпців, форми значень і кілька прикладів значень надіслано мовній моделі",
    "Loading proposals…": "Завантаження пропозицій…",
    "reviewing as {0}": "перевіряє: {0}",
    "Mapping proposals": "Пропозиції зіставлення",
    "Proposals": "Пропозиції",
    "{0} proposals, {1} pending review": "Пропозицій: {0}, очікують перевірки: {1}",
    "No proposals found.": "Пропозицій не знайдено.",
    "Looking in: {0}": "Пошук у: {0}",
    "Create a proposal": "Створити пропозицію",
    "Use this when a file’s column names are not the ones in your schema (for example “E-mail” instead of “email”). The program guesses which file column is which schema column and checks every guess against the real values in the file. Nothing leaves this computer. A different person then reviews the proposal on this page.":
        "Користуйтеся цим, коли назви стовпців файлу не збігаються з назвами у вашій схемі (наприклад, “E-mail” замість “email”). Програма вгадує, який стовпець файлу якому стовпцю схеми відповідає, і перевіряє кожну здогадку за справжніми значеннями у файлі. Нічого не залишає цей комп’ютер. Потім інша людина перевіряє пропозицію на цій сторінці.",
    "Schema (the file’s columns are matched to this)": "Схема (до неї зіставляються стовпці файлу)",
    "Your name (recorded as the proposer)": "Ваше ім’я (записується як автор пропозиції)",
    "To create a proposal, choose {0}.": "Щоб створити пропозицію, потрібні: {0}.",
    "Reading the file and checking the guesses…": "Читання файлу й перевірка здогадок…",
    "That is a metrics file: a proposal needs a data file and a schema.": "Це файл метрик: для пропозиції потрібні файл даних і схема.",
    "Not in the list? Add it on the Run a file tab, where you can paste its full path.":
        "Немає в списку? Додайте його на вкладці “Запуск файлу”, де можна вставити повний шлях до файлу.",
    "Proposal created for {0}. {1}.": "Пропозицію для {0} створено. {1}.",
    "Open it below to review it. A different person than {0} must approve it, so type another name there.":
        "Відкрийте її нижче, щоб перевірити. Схвалити її має інша людина, не {0}, тож введіть там інше ім’я.",
    "Prefer the command line?": "Віддаєте перевагу командному рядку?",
    "Only the command line can ask a language model instead of the built-in matcher (see Settings). Put --workdir first and make it this work folder, or the proposal is saved where this page does not look:":
        "Лише командний рядок може звернутися до мовної моделі замість вбудованого автономного засобу зіставлення (див. Налаштування). Вкажіть --workdir першим і задайте цю робочу папку, інакше пропозицію буде збережено там, де ця сторінка не шукає:",
    "(unnamed file)": "(файл без назви)",
    "{0} verified": "Підтверджено: {0}",
    "{0} need review": "Потребують перевірки: {0}",
    "{0} rejected": "Відхилено: {0}",
    "{0} required unmapped": "Обов’язкових без зіставлення: {0}",
    "INTEGRITY FAILED": "ЦІЛІСНІСТЬ ПОРУШЕНО",
    "Proposed by {0} · {1}{2} · policy {3} · {4}": "Запропоновано: {0} · {1}{2} · політика {3} · {4}",
    "{0} file(s) skipped": "Пропущено файлів: {0}",
    "Try again": "Спробувати ще раз",
    "← Back to proposals": "← Назад до пропозицій",
    "Error": "Помилка",
    "Error: {0}": "Помилка: {0}",
    "Loading…": "Завантаження…",
    "Your name": "Ваше ім’я",
    "Why? (required for overrides and rejections)": "Чому? (обов’язково для змін рішення та відхилень)",
    "Approve and create schema": "Схвалити й створити схему",
    "Reject proposal": "Відхилити пропозицію",
    "Go to approve / reject": "Перейти до схвалення / відхилення",
    "Next to decide": "Далі, що потребує рішення",
    "Only columns that need me": "Лише стовпці, що потребують мене",
    "the proposal failed its integrity check": "пропозиція не пройшла перевірку цілісності",
    "enter your name": "введіть ваше ім’я",
    "required column(s) not mapped: {0}": "не зіставлено обов’язкові стовпці: {0}",
    "add a note explaining your overrides and manual mappings": "додайте примітку з поясненням ваших змін і ручних зіставлень",
    "To approve: {0}.": "Щоб схвалити: {0}.",
    "Ready to approve.": "Готово до схвалення.",
    "your name": "ваше ім’я",
    "a note": "примітку",
    "This proposal was changed after it was created, so it can be neither approved nor rejected here. Create a fresh one with “datapipe map”.":
        "Цю пропозицію змінили після створення, тому її не можна ні схвалити, ні відхилити тут. Створіть нову за допомогою “datapipe map”.",
    "To reject, add {0}.": "Щоб відхилити, додайте {0}.",
    " and ": " та ",
    "Note: the reviewer must be a different person than the proposer ({0}).":
        "Зверніть увагу: перевіряти має інша особа, ніж та, що запропонувала ({0}).",
    "Include": "Включити",
    "Exclude": "Виключити",
    "Decision for {0}": "Рішення щодо {0}",
    "Values fit target type: {0} of {1}": "Значення відповідають цільовому типу: {0} із {1}",
    "Distinct values: {0}": "Унікальні значення: {0}",
    "Name similarity: {0}": "Схожість назв: {0}",
    "Other columns that also fit: {0}": "Інші стовпці, що також підходять: {0}",
    " maps to ": " зіставляється з ",
    "required": "обов’язковий",
    "Manual (by you)": "Вручну (вами)",
    "Chosen by you and checked against the source file just now. A note is required when you approve.":
        "Вибрано вами й щойно перевірено за вихідним файлом. Під час схвалення потрібна примітка.",
    "This replaces the proposed mapping from {0}.": "Це замінює запропоноване зіставлення зі стовпця {0}.",
    "Remove manual mapping": "Прибрати ручне зіставлення",
    "confidence {0}": "впевненість {0}",
    "Provider confidence": "Впевненість постачальника",
    "Provider says (unverified text): ": "Постачальник пише (неперевірений текст): ",
    "Rejected by the deterministic checks. It cannot be included.": "Відхилено детермінованими перевірками. Це зіставлення не можна включити.",
    "Not decided yet. If you leave it, this column is left out.": "Ще не вирішено. Якщо залишити так, цей стовпець буде пропущено.",
    "Required, not mapped": "Обов’язковий, не зіставлений",
    "Not mapped": "Не зіставлено",
    "The provider found no source for this required column. Approval is blocked until you choose one.":
        "Постачальник не знайшов джерела для цього обов’язкового стовпця. Схвалення заблоковано, доки ви його не виберете.",
    "No source column chosen.": "Вихідний стовпець не вибрано.",
    "Manual: ← {0}": "Вручну: ← {0}",
    "Proposed: ← {0} (verified)": "Запропоновано: ← {0} (підтверджено)",
    "Proposed: ← {0} (reviewed by you)": "Запропоновано: ← {0} (переглянуто вами)",
    "Proposed: ← {0} (not decided yet, left out for now)": "Запропоновано: ← {0} (ще не вирішено, поки пропущено)",
    "Proposed: ← {0} (currently excluded)": "Запропоновано: ← {0} (зараз виключено)",
    "Remove my manual mapping": "Прибрати моє ручне зіставлення",
    "Keep the proposed mapping (or choose another)…": "Залишити запропоноване зіставлення (або вибрати інше)…",
    "Choose a file column…": "Виберіть стовпець файлу…",
    "(used for {0})": "(використано для {0})",
    "Use a different file column": "Використати інший стовпець файлу",
    "Checking against the source file…": "Перевірка за вихідним файлом…",
    "{0} need your decision": "Потребують вашого рішення: {0}",
    "{0} required column(s) unmapped": "Обов’язкових стовпців без зіставлення: {0}",
    "{0} refused by the checks": "Відхилено перевірками: {0}",
    "{0} mapped by you": "Зіставлено вами: {0}",
    "Integrity check failed: the verdicts below cannot be trusted, so this proposal cannot be approved.":
        "Перевірку цілісності не пройдено: наведеним нижче вердиктам не можна довіряти, тому цю пропозицію не можна схвалити.",
    "The schema has no columns.": "У схемі немає стовпців.",
    "Every column is verified or refused by the checks; nothing needs your decision.":
        "Кожен стовпець підтверджено або відхилено перевірками; жоден не потребує вашого рішення.",
    "({0} of {1})": "({0} із {1})",
    "Choosing a different file column needs the original data file to verify your choice.":
        "Щоб вибрати інший стовпець файлу, потрібен оригінальний файл даних для перевірки вашого вибору.",
    "Start the review with --data-dir <folder containing the file>.": "Запустіть перевірку з параметром --data-dir <папка з файлом>.",
    ". Schema file: {0}": ". Файл схеми: {0}",
    "Download schema JSON": "Завантажити схему JSON",
    "Approved. Schema created: {0} (fingerprint {1})": "Схвалено. Схему створено: {0} (відбиток {1})",
    "Next, run your data file with this schema. Replace <your-file> and <analysis.json> with your own files:":
        "Далі запустіть ваш файл даних із цією схемою. Замініть <your-file> і <analysis.json> вашими файлами:",
    "Back to proposals": "Назад до пропозицій",
    "Reviewer": "Перевіряє",
    "Note": "Примітка",
    "Required columns without any mapping: {0}. Approval is blocked until they are mapped (use “Use a different file column” on the card).":
        "Обов’язкові стовпці без жодного зіставлення: {0}. Схвалення заблоковано, доки їх не зіставлено (скористайтеся пунктом “Використати інший стовпець файлу” на картці).",
    "← All proposals": "← Усі пропозиції",
    "Proposal": "Пропозиція",
    "Proposal {0}, {1}": "Пропозиція {0}, {1}",
    "INTEGRITY CHECK FAILED: this proposal was modified after it was created. Do not approve it.":
        "ПЕРЕВІРКУ ЦІЛІСНОСТІ НЕ ПРОЙДЕНО: цю пропозицію змінили після створення. Не схвалюйте її.",
    "Proposed by ": "Запропоновано: ",
    "Data sent out: ": "Надіслано назовні: ",
    "Details and help": "Подробиці та довідка",
    "Source file": "Вихідний файл",
    "Provider": "Постачальник",
    "Thresholds": "Пороги",
    "confidence ≥ {0}, value fit ≥ {1}": "впевненість ≥ {0}, відповідність значень ≥ {1}",
    "Exactly what was sent": "Що саме було надіслано",
    "How to read this page": "Як читати цю сторінку",
    "One card per schema column; the ones that need you come first. Verified items are included by default, items that need review are left out until you include them, and refused items cannot be included. To use a different file column, choose it on the card: it is checked against the real values in the source file, and a note is required.":
        "Одна картка на стовпець схеми; спершу ті, що потребують вас. Підтверджені зіставлення включено за замовчуванням, ті, що потребують перевірки, пропускаються, доки ви їх не включите, а відхилені включити не можна. Щоб використати інший стовпець файлу, виберіть його на картці: його буде перевірено за справжніми значеннями у вихідному файлі, і потрібна примітка.",
    "Values fit target type: how many of the non-empty values in the file column parse as the target type. This is the hard check; below the threshold the mapping is refused.":
        "Значення відповідають цільовому типу: скільки непорожніх значень стовпця файлу розбираються як цільовий тип. Це жорстка перевірка; нижче порогу зіставлення відхиляється.",
    "Distinct values: share of values that are different from each other. Expect ~100% for an ID column and a low figure for a flag or category; it only matters when the target must be unique.":
        "Унікальні значення: частка значень, які відрізняються одне від одного. Для стовпця з ідентифікаторами очікуйте ~100%, для прапорця чи категорії — низьке значення; це важливо лише тоді, коли ціль має бути унікальною.",
    "Name similarity: how alike the file column name and the schema column name are. It is a hint, not proof.":
        "Схожість назв: наскільки схожі назва стовпця у файлі та назва стовпця в схемі. Це підказка, а не доказ.",
    "Other columns that also fit: more than one column would pass the type check, so the name and the data alone cannot decide; you must.":
        "Інші стовпці, що також підходять: перевірку типу пройшов би не один стовпець, тож лише назва й дані не можуть вирішити; вирішувати маєте ви.",
    "Mappings": "Зіставлення",
    "File columns not used": "Невикористані стовпці файлу",
    "none": "немає",
    "Under a strict policy, unused file columns count as schema drift and block runs.":
        "За суворої політики невикористані стовпці файлу вважаються відхиленням від схеми й блокують запуски.",
    "Approved by {0} on {1}": "Схвалено: {0}, {1}",
    "Rejected by {0} on {1}": "Відхилено: {0}, {1}",
    "Done": "Готово",
    "Every row passed the checks.": "Усі рядки пройшли перевірки.",
    "Done, with warnings": "Готово, із попередженнями",
    "Finished. Some rows were set aside; the list and the reasons are in the files below.":
        "Завершено. Деякі рядки відкладено; їх перелік і причини — у файлах нижче.",
    "Waiting for a second person": "Очікує другу особу",
    "Stopped by the policy": "Зупинено політикою",
    "The policy refused to produce results. The reasons are listed below.": "Політика відмовила у створенні результатів. Причини наведено нижче.",
    "Could not finish": "Не вдалося завершити",
    "The run stopped with an error. The reasons are listed below.": "Запуск зупинився через помилку. Причини наведено нижче.",
    "Schema needs confirming": "Схему потрібно підтвердити",
    "Review the schema, then run again.": "Перегляньте схему, потім запустіть ще раз.",
    "Low: personal columns are kept as they are. Use for data that is not sensitive.":
        "Low (низька): персональні стовпці залишаються як є. Для даних, що не є чутливими.",
    "Business: personal columns are masked in the outputs. A small share of bad rows is tolerated (5%).":
        "Business (бізнес): персональні стовпці маскуються у вихідних файлах. Невелика частка помилкових рядків допускається (5%).",
    "Regulated: stricter. Any bad row stops the run, and a second person must sign off.":
        "Regulated (регульована): суворіше. Будь-який помилковий рядок зупиняє запуск, і результат має підтвердити друга особа.",
    "chosen by you": "вибрано вами",
    "Choose a file…": "Виберіть файл…",
    "No data files found": "Файлів даних не знайдено",
    "Choose a schema…": "Виберіть схему…",
    "No schema files found": "Файлів схем не знайдено",
    "No metrics (cleaning only)": "Без метрик (лише очищення)",
    "Run": "Запустити",
    "Draft a schema from the chosen file": "Створити чернетку схеми з вибраного файлу",
    "Create a fake sample file to try": "Створити вигаданий зразок файлу для спроби",
    "{0}: a file this big is read in pieces, so memory stays flat (it needs free disk space for the work files).":
        "{0}: такий великий файл читається частинами, тому пам’ять не росте (потрібне вільне місце на диску для робочих файлів).",
    "⚠ {0}: loading it needs roughly {1} GB of memory, and the limit is {2} GB, so the run will probably be refused. Raise the memory limit in Settings (only if this computer has that much free RAM).":
        "⚠ {0}: для завантаження потрібно приблизно {1} ГБ пам’яті, а ліміт — {2} ГБ, тож запуск, імовірно, відхилять. Збільште ліміт пам’яті в налаштуваннях (лише якщо на цьому комп’ютері стільки вільної оперативної пам’яті).",
    "{0}: needs roughly {1} GB of memory (limit {2} GB).": "{0}: потрібно приблизно {1} ГБ пам’яті (ліміт {2} ГБ).",
    "{0}: needs roughly {1} GB of memory.": "{0}: потрібно приблизно {1} ГБ пам’яті.",
    "Your Settings limit files to {0} MB.": "Згідно з налаштуваннями файли обмежено {0} МБ.",
    "Memory limit from Settings: {0} GB.": "Ліміт пам’яті з налаштувань: {0} ГБ.",
    "a data file": "файл даних",
    "a schema": "схема",
    "To run, choose {0}.": "Щоб запустити, потрібні: {0}.",
    "No file chosen.": "Файл не вибрано.",
    "Choose a file on this computer…": "Вибрати файл на цьому комп’ютері…",
    "Use this file": "Використати цей файл",
    "The file window is open. Look for it on your desktop, it may be behind this page.":
        "Вікно вибору файлу відкрито. Пошукайте його на робочому столі, воно може бути за цією сторінкою.",
    "Checking the file…": "Перевірка файлу…",
    "This schema fits the file: {0} of its {1} columns are in the file": "Ця схема підходить до файлу: {0} із {1} її стовпців є у файлі",
    "({0} file columns are not in the schema)": "(стовпців файлу, яких немає в схемі: {0})",
    "⚠ This schema does not fit this file: {0} required columns are missing (for example {1}), and only {2} of {3} schema columns are in the file. The run would be stopped.":
        "⚠ Ця схема не підходить до цього файлу: бракує обов’язкових стовпців: {0} (наприклад {1}), а у файлі є лише {2} із {3} стовпців схеми. Запуск було б зупинено.",
    "✓ The metrics fit this schema.": "✓ Метрики підходять до цієї схеми.",
    "⚠ This metrics file does not fit: the metric “{0}” uses “{1}”, which is personal data that this policy keeps out of the metrics, so the run would stop.":
        "⚠ Цей файл метрик не підходить: метрика “{0}” використовує “{1}” — це персональні дані, які ця політика не пускає в метрики, тому запуск зупиниться.",
    "⚠ This metrics file does not fit this schema: the metric “{0}” needs the column “{1}”, which the schema does not have, so the run would stop.":
        "⚠ Цей файл метрик не підходить до цієї схеми: метриці “{0}” потрібен стовпець “{1}”, якого в схемі немає, тому запуск зупиниться.",
    "⚠ This metrics file does not fit this schema: the metric “{0}” cannot run, so the run would stop.":
        "⚠ Цей файл метрик не підходить до цієї схеми: метрика “{0}” не може виконатися, тому запуск зупиниться.",
    "Run without metrics": "Запустити без метрик",
    "Use {0} instead (fits)": "Використати {0} натомість (підходить)",
    "None of the listed schemas fits; use “Draft a schema from the chosen file”.":
        "Жодна зі схем у списку не підходить; скористайтеся кнопкою “Створити чернетку схеми з вибраного файлу”.",
    "Data file": "Файл даних",
    "Not in the list? Choose it from anywhere on this computer.": "Немає в списку? Виберіть його будь-де на цьому комп’ютері.",
    "Nothing in the list yet. Choose a file from anywhere on this computer.": "У списку поки нічого немає. Виберіть файл будь-де на цьому комп’ютері.",
    "Everything stays on this computer. Pick a data file and the schema that describes it; the cleaned data, the bad rows and the metrics are written to a new run folder.":
        "Усе залишається на цьому комп’ютері. Виберіть файл даних і схему, що його описує; очищені дані, помилкові рядки та метрики записуються в нову папку запуску.",
    "Schema (what each column should look like)": "Схема (як має виглядати кожен стовпець)",
    "No schema yet? Choose the file, then use the draft button below.": "Ще немає схеми? Виберіть файл, а потім скористайтеся кнопкою створення чернетки нижче.",
    "Metrics (what the report should answer)": "Метрики (на що має відповісти звіт)",
    "Policy": "Політика",
    "Your name (goes into the audit log)": "Ваше ім’я (потрапляє до журналу аудиту)",
    "Or paste the full path of a file": "Або вставте повний шлях до файлу",
    "Paste the full path of a file (no file window is available here)": "Вставте повний шлях до файлу (вікно вибору файлу тут недоступне)",
    "Full path of a data, schema or metrics file": "Повний шлях до файлу даних, схеми або метрик",
    "Where the lists come from": "Звідки беруться списки",
    "The lists show the files in these folders, plus the files you chose yourself: the app remembers the last {0}, newest first, even after you close it. Choosing never copies a file; the run reads it where it is.":
        "У списках показано файли з цих папок і файли, які ви вибрали самі: програма пам’ятає останні {0} (найновіші першими) навіть після закриття. Вибір ніколи не копіює файл; запуск читає його там, де він лежить.",
    "The list of chosen files is kept as paths in the work folder (recent-files.json). “Forget the files I chose” empties it; the files themselves are not touched.":
        "Список вибраних файлів зберігається як шляхи в робочій папці (recent-files.json). Кнопка “Забути вибрані мною файли” очищає його; самі файли не змінюються.",
    "Forget the files I chose": "Забути вибрані мною файли",
    "Forgot {0} chosen file(s). The files themselves are untouched.": "Забуто вибраних файлів: {0}. Самі файли не змінено.",
    "You can also drop a file into the inbox folder inside the work folder, or start the app with another folder: python -m datapipe app --data-dir <folder> (repeat the option for several folders). Schema and metrics files are found in the same folders and in examples/.":
        "Також можна покласти файл у папку inbox усередині робочої папки або запустити програму з іншою папкою: python -m datapipe app --data-dir <папка> (параметр можна повторити для кількох папок). Файли схем і метрик шукаються в тих самих папках і в examples/.",
    "Refresh the lists": "Оновити списки",
    "Earlier runs": "Попередні запуски",
    "None yet.": "Поки немає.",
    "(file)": "(файл)",
    "{0} valid of {1} rows": "{0} коректних із {1} рядків",
    "Creating a fake file of about 2 MB…": "Створення вигаданого файлу приблизно на 2 МБ…",
    "Reading the file…": "Читання файлу…",
    "Draft saved ({0} columns): {1}.": "Чернетку збережено (стовпців: {0}): {1}.",
    "Starting…": "Запуск…",
    "Running {0}… {1} s. A 100 MB file takes about 1–2 minutes; keep this page open.":
        "Виконується {0}… {1} с. Файл на 100 МБ обробляється приблизно 1–2 хвилини; залишайте цю сторінку відкритою.",
    "The run could not start: {0}": "Не вдалося запустити: {0}",
    "unknown error": "невідома помилка",
    "Result for {0}": "Результат для {0}",
    "file": "файл",
    "{0} rows read": "Прочитано рядків: {0}",
    "{0} valid": "Коректних: {0}",
    "{0} set aside": "Відкладено: {0}",
    "{0} cross-checks, {1} mismatches": "Перехресних перевірок: {0}, розбіжностей: {1}",
    "Cleaned data (clean.csv)": "Очищені дані (clean.csv)",
    "Bad rows and why (quarantine.csv)": "Помилкові рядки та причини (quarantine.csv)",
    "Report (report.md)": "Звіт (report.md)",
    "Result (result.json)": "Результат (result.json)",
    "Issues (issues.json)": "Проблеми (issues.json)",
    "Download (saved copies are also in the run folder):": "Завантажити (збережені копії також лежать у папці запуску):",
    "The metrics as CSV, to open in Excel or Numbers:": "Метрики у форматі CSV, щоб відкрити в Excel або Numbers:",
    "All metrics (CSV files in a .zip)": "Усі метрики (файли CSV в архіві .zip)",
    "Run folder: {0}": "Папка запуску: {0}",
    "Do not edit and re-save clean.csv: its checksum is recorded in the audit log.":
        "Не редагуйте й не зберігайте повторно clean.csv: його контрольну суму записано в журнал аудиту.",
    "Open the run folder": "Відкрити папку запуску",
    "The folder is open. Look for it on your desktop, it may be behind this page.": "Папку відкрито. Пошукайте її на робочому столі, вона може бути за цією сторінкою.",
    "The cleaned data is only written when every check passes, so nothing was written for this run. Running again without the metrics file gives you the cleaned data.":
        "Очищені дані записуються лише тоді, коли проходять усі перевірки, тому для цього запуску нічого не записано. Повторний запуск без файлу метрик дасть вам очищені дані.",
    "Run again without metrics": "Запустити ще раз без метрик",
    "Preview of the cleaned data": "Попередній перегляд очищених даних",
    "The first {0} of {1} rows of clean.csv; the file has all of them.": "Перші {0} із {1} рядків clean.csv; у файлі є всі.",
    "The first {0} rows of clean.csv; the file has all of them.": "Перші {0} рядків clean.csv; у файлі є всі.",
    "Personal columns are masked here exactly as in the file.": "Персональні стовпці тут замасковано так само, як у файлі.",
    "Only the first {0} of {1} columns are shown.": "Показано лише перші {0} із {1} стовпців.",
    "Download this table (CSV)": "Завантажити цю таблицю (CSV)",
    "Showing the first {0} of {1} rows. The report file has all of them.": "Показано перші {0} із {1} рядків. У файлі звіту є всі.",
    "KB": "КБ",
    "MB": "МБ",
    "Follow my computer": "Як на моєму комп’ютері",
    "Light": "Світла",
    "Dark": "Темна",
    "Save settings": "Зберегти налаштування",
    "Left empty, the {0} policy loads a file whole up to {1} MB and an estimated {2} GB of memory.":
        "Якщо залишити порожнім, політика {0} завантажує файл цілком до {1} МБ і приблизно {2} ГБ пам’яті.",
    "Raise the memory limit only on a computer that really has that much free RAM (a file needs about 25 times its size).":
        "Збільшуйте ліміт пам’яті лише на комп’ютері, де справді є стільки вільної оперативної пам’яті (файлу потрібно приблизно у 25 разів більше за його розмір).",
    "A larger CSV or TSV file is read in chunks instead, so memory stays flat: up to {0} GB, using disk space for the work files.":
        "Більший файл CSV або TSV натомість читається частинами, тож пам’ять не росте: до {0} ГБ, а для робочих файлів використовується місце на диску.",
    "A limit entered here applies to both ways of reading.": "Ліміт, указаний тут, діє для обох способів читання.",
    "Saving…": "Збереження…",
    "Saved. The next run uses these settings.": "Збережено. Наступний запуск використає ці налаштування.",
    "Saved in the work folder on this computer, so they are still here the next time you start the app.":
        "Зберігається в робочій папці на цьому комп’ютері, тож налаштування залишаться й під час наступного запуску програми.",
    "Your name (default for new runs)": "Ваше ім’я (типове для нових запусків)",
    "Default policy": "Типова політика",
    "Largest file to accept, in MB (empty = policy limit)": "Найбільший файл, що приймається, у МБ (порожньо = ліміт політики)",
    "Memory limit in GB (empty = policy limit)": "Ліміт пам’яті у ГБ (порожньо = ліміт політики)",
    "Language": "Мова",
    "Appearance": "Вигляд",
    "Another server (type the address)": "Інший сервер (введіть адресу)",
    "For example llama3.2": "Наприклад, llama3.2",
    "Check connection and find models": "Перевірити з’єднання та знайти моделі",
    "Save connection": "Зберегти з’єднання",
    "Forget connection": "Забути з’єднання",
    "● Runs on this computer: nothing leaves it.": "● Працює на цьому комп’ютері: нічого не виходить за його межі.",
    "⚠ Remote server or cloud model: the column names and a summary of the value patterns are sent to it. Run the map command with --dry-run to see exactly what.":
        "⚠ Віддалений сервер або хмарна модель: назви стовпців і підсумок шаблонів значень надсилаються їй. Запустіть команду map з параметром --dry-run, щоб побачити, що саме.",
    "Saved: {0}, model {1}. The map command uses this when you give no address or model.":
        "Збережено: {0}, модель {1}. Команда map використовує це, якщо ви не вказали адресу чи модель.",
    "Saved: {0}, no model chosen yet. The map command uses this when you give no address or model.":
        "Збережено: {0}, модель ще не вибрано. Команда map використовує це, якщо ви не вказали адресу чи модель.",
    "Nothing saved yet. The map command then uses the built-in offline matcher, or the address you give it.":
        "Поки нічого не збережено. Тоді команда map використовує вбудований автономний засіб зіставлення або адресу, яку ви їй дасте.",
    "Checking…": "Перевірка…",
    "Stop datapipe": "Зупинити datapipe",
    "Stopping…": "Зупинка…",
    "Stop datapipe now? Nothing is lost; you can start it again later like any other program.":
        "Зупинити datapipe зараз? Нічого не буде втрачено; пізніше його можна запустити знову, як будь-яку іншу програму.",
    "datapipe has stopped": "datapipe зупинено",
    "Stopped": "Зупинено",
    "You can close this tab. To use datapipe again, start the program again.":
        "Цю вкладку можна закрити. Щоб знову користуватися datapipe, запустіть програму ще раз.",
    "datapipe is no longer answering: it was stopped, or this page is out of date. Start datapipe again, then open the new page it shows.":
        "datapipe більше не відповідає: його зупинено, або ця сторінка застаріла. Запустіть datapipe знову й відкрийте нову сторінку, яку воно покаже.",
    "(answered in {0} ms)": "(відповів за {0} мс)",
    "The model “{0}” is not one of them.": "Моделі “{0}” серед них немає.",
    "Click the Model box to pick one.": "Клацніть поле “Модель”, щоб вибрати одну.",
    "This is not a model on your computer. Saving it means that mapping columns will send the column names and value patterns to that server. Do you want to save it anyway?":
        "Це не модель на вашому комп’ютері. Якщо зберегти її, під час зіставлення стовпців назви стовпців і шаблони значень надсилатимуться на цей сервер. Усе одно зберегти?",
    "Yes, save this remote server": "Так, зберегти цей віддалений сервер",
    "Cancel": "Скасувати",
    "Connection saved.": "З’єднання збережено.",
    "Saved connection removed.": "Збережене з’єднання видалено.",
    "On this page": "На цій сторінці",
    "General": "Загальні",
    "Language model": "Мовна модель",
    "Key": "Ключ",
    "About": "Про програму",
    "Language model (optional)": "Мовна модель (необов’язково)",
    "Used when you map a new file’s columns with a model instead of the built-in offline matcher (the map command with --provider openai-compat). The Run tab does not use it. Pick the program that serves your model, check that it answers, and choose a model from its list.":
        "Використовується, коли ви зіставляєте стовпці нового файлу за допомогою моделі замість вбудованого автономного засобу (команда map з --provider openai-compat). Вкладка “Запуск файлу” її не використовує. Виберіть програму, що обслуговує вашу модель, перевірте, що вона відповідає, і виберіть модель зі списку.",
    "Model server": "Сервер моделі",
    "Address": "Адреса",
    "Usually ends with /v1. Plain http works only for this computer; anything else must use https.":
        "Зазвичай закінчується на /v1. Звичайний http працює лише для цього комп’ютера; усе інше має використовувати https.",
    "Model": "Модель",
    "Check the connection to fill this list.": "Перевірте з’єднання, щоб заповнити цей список.",
    "Save key": "Зберегти ключ",
    "Remove saved key": "Видалити збережений ключ",
    "Saved. Paste a new key to replace it": "Збережено. Вставте новий ключ, щоб замінити його",
    "Paste your key": "Вставте ваш ключ",
    "A key is saved on this computer.": "Ключ збережено на цьому комп’ютері.",
    "No key is saved.": "Ключ не збережено.",
    "The environment variable DATAPIPE_LLM_API_KEY is set and takes priority over the saved key.":
        "Змінну середовища DATAPIPE_LLM_API_KEY задано, і вона має пріоритет над збереженим ключем.",
    "File: {0}": "Файл: {0}",
    "Working…": "Виконується…",
    "Key saved.": "Ключ збережено.",
    "Saved key removed.": "Збережений ключ видалено.",
    "Key for the model server (optional)": "Ключ для сервера моделі (необов’язково)",
    "Only needed when the server above asks for a key, such as a hosted service or LM Studio with a key switched on.":
        "Потрібен, лише якщо сервер вище просить ключ, наприклад хмарний сервіс або LM Studio з увімкненим ключем.",
    "Ollama on this computer needs none.": "Ollama на цьому комп’ютері його не потребує.",
    "Stored as plain text in your own user folder, not in the work folder. It is sent to the server address above (when you check the connection) and to the address you give the map command, so save one only for a server you trust.":
        "Зберігається звичайним текстом у вашій власній папці користувача, а не в робочій папці. Він надсилається на адресу сервера вище (коли ви перевіряєте з’єднання) і на адресу, яку ви даєте команді map, тож зберігайте ключ лише для сервера, якому довіряєте.",
    "Stored in Windows Credential Manager.": "Зберігається в Диспетчері облікових даних Windows.",
    "Stored in Windows Credential Manager, encrypted for your Windows login: not in the work folder and not in a file. It is sent to the server address above (when you check the connection) and to the address you give the map command, so save one only for a server you trust.":
        "Зберігається в Диспетчері облікових даних Windows, зашифровано для вашого облікового запису Windows: не в робочій папці й не у файлі. Ключ надсилається на адресу сервера вище (коли ви перевіряєте з’єднання) і на адресу, яку ви даєте команді map, тож зберігайте ключ лише для сервера, якому довіряєте.",
    "It is never shown again; to change it, paste a new one.": "Його більше ніколи не показують; щоб змінити, вставте новий.",
    "API key": "Ключ API",
    "Check the audit log": "Перевірити журнал аудиту",
    "OK: {0} records. {1}": "OK: записів: {0}. {1}",
    "PROBLEM: {0} records. {1}": "ПРОБЛЕМА: записів: {0}. {1}",
    "About this installation": "Про цю інсталяцію",
    "Version": "Версія",
    "(standalone program)": "(окрема програма)",
    "Engine": "Рушій",
    "System": "Система",
    "Work folder (results, audit log, settings)": "Робоча папка (результати, журнал аудиту, налаштування)",
    "Folders it reads data from": "Папки, з яких читаються дані",
    "(none)": "(немає)",
    "You have decisions that are not saved yet. Leave this proposal and discard them?":
        "У вас є рішення, які ще не збережено. Залишити цю пропозицію й відкинути їх?",
    # ---- added in 0.3.0
    "How much this page shows": "Скільки показує ця сторінка",
    "Simple": "Просто",
    "All options": "Усі можливості",
    "Simple: three steps": "Просто: три кроки",
    "Three steps. For schemas, metrics and file paths choose “All options”.": "Три кроки. Для схем, метрик і шляхів до файлів виберіть «Усі можливості».",
    "Every choice is on show. New here? Choose “Simple”.": "Показано всі налаштування. Ви тут уперше? Виберіть «Просто».",
    "What the “Run a file” page shows": "Що показує сторінка «Запуск файлу»",
    "Step 1. Choose your file": "Крок 1. Виберіть файл",
    "Step 2. What is in the file?": "Крок 2. Що у файлі?",
    "Step 3. Your name (goes into the audit log)": "Крок 3. Ваше ім’я (потрапить до журналу аудиту)",
    "Check my file": "Перевірити мій файл",
    "Next: look at the columns": "Далі: переглянути стовпці",
    "Nothing personal (keep everything as it is)": "Нічого особистого (залишити все як є)",
    "Names, e-mails or other personal data (hide them in the result)": "Імена, пошта чи інші персональні дані (приховати в результаті)",
    "Official or medical data (strict: a second person signs)": "Офіційні чи медичні дані (суворо: підписує друга людина)",
    "datapipe checks every row of your table, sets the bad ones aside with the reason, and gives you a clean file and a report. Your original is never changed, and nothing leaves this computer.":
        "datapipe перевіряє кожен рядок вашої таблиці, відкладає проблемні рядки з поясненням і дає вам чистий файл та звіт. Оригінал ніколи не змінюється, і нічого не залишає цей комп’ютер.",
    "This kind of file is new to datapipe. Press the button: it reads the file and suggests what each column should hold, and you only confirm.":
        "Такого файлу datapipe ще не бачив. Натисніть кнопку: програма прочитає файл і запропонує, що має бути в кожному стовпці, а ви лише підтвердите.",
    "It can be Excel (.xlsx), CSV, TSV, JSON, JSON Lines or an SQL dump.": "Підходять Excel (.xlsx), CSV, TSV, JSON, JSON Lines або дамп SQL.",
    "Totals and groupings for the report. Optional: without them you still get the cleaned data and a summary of every column.":
        "Підсумки й групування для звіту. Необов’язково: і без них ви отримаєте очищені дані та зведення по кожному стовпцю.",
    "{0}: a small file, any computer can handle it.": "{0}: невеликий файл, упорається будь-який комп’ютер.",
    "⚠ The file has {0} columns this schema does not describe. The regulated policy stops such a run: add them to the schema, or choose another policy.":
        "⚠ Стовпців, яких немає в цій схемі: {0}. Політика regulated зупиняє такий запуск: додайте їх до схеми або виберіть іншу політику.",
    "Check what datapipe understood about the columns": "Перевірте, як datapipe зрозумів стовпці",
    "This is a guess from the values in the file. Correct what is wrong: only you know what the columns mean. Row 1 is the first row under the header.":
        "Це припущення на основі значень у файлі. Виправте, що не так: лише ви знаєте, що означають стовпці. Рядок 1 — перший рядок під заголовком.",
    "Column": "Стовпець",
    "What it holds": "Що в ньому",
    "Must be filled in": "Має бути заповнено",
    "Personal data": "Персональні дані",
    "No repeats": "Без повторів",
    "In your file": "У вашому файлі",
    "What the column {0} holds": "Що містить стовпець {0}",
    "Text": "Текст",
    "Whole number": "Ціле число",
    "Number (with decimals)": "Число (з дробовою частиною)",
    "Date (2026-01-31)": "Дата (2026-01-31)",
    "Yes / no": "Так / ні",
    "⚠ Does not fit this type: {0} (rows {1}). Those rows will be set aside.": "⚠ Не відповідають цьому типу: {0} (рядки {1}). Ці рядки буде відкладено.",
    "⚠ Empty: {0} (rows {1}). Those rows will be set aside.": "⚠ Порожніх: {0} (рядки {1}). Ці рядки буде відкладено.",
    "Empty: {0} (rows {1}). Allowed, unless you tick “Must be filled in”.":
        "Порожніх: {0} (рядки {1}). Це дозволено, якщо не поставити позначку «Має бути заповнено».",
    "Personal data (names, e-mails, phones) is hidden in the results unless the file is marked as not sensitive. “No repeats” suits a number or code that belongs to one row only.":
        "Персональні дані (імена, пошта, телефони) приховуються в результатах, якщо файл не позначено як нечутливий. «Без повторів» підходить для номера чи коду, що належить лише одному рядку.",
    "Looks right: save": "Усе правильно: зберегти",
    "Saved. Now press “Check my file”.": "Збережено. Тепер натисніть «Перевірити мій файл».",
    "Saved as {0} and chosen. Now press “Run”.": "Збережено як {0} і вибрано. Тепер натисніть «Запустити».",
    "How it works, and what every button does": "Як це працює і що робить кожна кнопка",
    "What happens to your file": "Що відбувається з вашим файлом",
    "The file is read as it is; the original is never changed. A fingerprint (SHA-256) of it goes into the audit log.":
        "Файл читається як є; оригінал ніколи не змінюється. Його відбиток (SHA-256) потрапляє до журналу аудиту.",
    "Every value is checked against the schema: is it really a number, a date, is it filled in, does it repeat? Nothing is repaired or guessed.":
        "Кожне значення перевіряється за схемою: чи це справді число, дата, чи воно заповнене, чи не повторюється? Нічого не виправляється й не вгадується.",
    "A row with a problem is set aside in quarantine.csv with the reason. The good rows go on.":
        "Рядок із проблемою відкладається у quarantine.csv разом із причиною. Добрі рядки йдуть далі.",
    "The DuckDB engine on this computer works out the numbers, and a second, independent calculation must agree with every column total.":
        "Рушій DuckDB на цьому комп’ютері обчислює числа, а друге, незалежне обчислення має збігтися з підсумком кожного стовпця.",
    "You get the cleaned data (CSV and Excel) and a report. A clean file is only written when every check passed.":
        "Ви отримуєте очищені дані (CSV та Excel) і звіт. Чистий файл записується, лише коли всі перевірки пройдено.",
    "What the parts of this page are": "Що є на цій сторінці",
    "opens the normal file window. The file is not copied or uploaded anywhere.":
        "відкриває звичайне вікно вибору файлу. Файл нікуди не копіюється й не завантажується.",
    "makes a table of invented buyers with a few deliberate mistakes, so that you can practise without your own data.":
        "створює таблицю вигаданих покупців із кількома навмисними помилками, щоб потренуватися без власних даних.",
    "for when you already know where the file is; it does the same as the file window.":
        "якщо ви вже знаєте, де лежить файл; робить те саме, що й вікно вибору.",
    "reads the file and suggests the type of every column, for you to correct and save.":
        "читає файл і пропонує тип кожного стовпця, а ви виправляєте та зберігаєте.",
    "the rules for one kind of file. Made once, used for every file of that kind.":
        "правила для одного виду файлів. Створюються один раз і діють для всіх таких файлів.",
    "a small file of questions in SQL (totals, groupings). Without it the report has a summary of every column.":
        "невеликий файл із запитами SQL (підсумки, групування). Без нього у звіті буде зведення по кожному стовпцю.",
    "the folders the app looks in, and the list of files you chose before.": "папки, у яких програма шукає файли, і список файлів, вибраних раніше.",
    "for a file whose columns are named differently from the schema (“E-mail” instead of “email”): the program proposes which is which, a second person confirms.":
        "для файлу, де стовпці названо інакше, ніж у схемі («E-mail» замість «email»): програма пропонує відповідність, друга людина підтверджує.",
    "your name, the usual policy, light or dark, language, size limits, an optional language model, and a check that the audit log is unchanged.":
        "ваше ім’я, звична політика, світла чи темна тема, мова, ліміти розміру, необов’язкова мовна модель і перевірка, що журнал аудиту не змінено.",
    "Which policy to choose": "Яку політику вибрати",
    "policy: {0}": "політика: {0}",
    "Everything in one Excel file (.xlsx)": "Усе в одному файлі Excel (.xlsx)",
    "What to do: open quarantine.csv, it lists every bad row with the reason. Correct those rows in your own file and run it again.":
        "Що робити: відкрийте quarantine.csv, там кожен проблемний рядок і причина. Виправте ці рядки у своєму файлі та запустіть ще раз.",
    "The business policy stops when more than 5% of the rows are bad. To get the good rows anyway, choose the policy for data that is not sensitive (low): it has no such limit, but it does not hide personal data.":
        "Політика business зупиняється, коли проблемних рядків понад 5%. Щоб усе одно отримати добрі рядки, виберіть політику для нечутливих даних (low): вона не має такої межі, але й не приховує персональні дані.",
    "What to do: download the Excel file. It has the cleaned data, the rows set aside with the reasons, and a summary of the columns.":
        "Що робити: завантажте файл Excel. У ньому очищені дані, відкладені рядки з причинами та зведення по стовпцях.",
    "What to do: download the cleaned data below.": "Що робити: завантажте очищені дані нижче.",
    "Rows set aside: {0}. They are not in the cleaned data; correct them in your own file and run it again if you need them.":
        "Відкладено рядків: {0}. Їх немає в очищених даних; якщо вони потрібні, виправте їх у своєму файлі та запустіть ще раз.",
    "Summary of the columns": "Зведення по стовпцях",
    "Filled in": "Заповнено",
    "Empty": "Порожньо",
    "Different values": "Різних значень",
    "Smallest": "Найменше",
    "Largest": "Найбільше",
    "Sum": "Сума",
    "hidden": "приховано",
    "Only the rows that passed every check are counted here.": "Тут враховано лише рядки, що пройшли всі перевірки.",
    "Finished. Under this policy the result only counts once a second person has looked at it and signed it, further down on this page.":
        "Завершено. За цією політикою результат чинний лише після того, як друга людина перегляне його й підпише нижче на цій сторінці.",
    "Signed off": "Підписано",
    "Signed off by {0} on {1}. Run by {2}.": "Підписано: {0}, {1}. Запуск виконано: {2}.",
    "Note: {0}": "Примітка: {0}",
    "Sign-off by a second person": "Підпис другої людини",
    "Who is it? Any colleague who did not make this run and can judge the data: a team lead, another analyst, a data protection officer. They come to this computer (or you call them over), look at the numbers, the preview and the rows set aside, and sign with their own name.":
        "Хто це? Будь-який колега, який не робив цього запуску й може оцінити дані: керівник групи, інший аналітик, відповідальний за захист даних. Він підходить до цього комп’ютера, дивиться на числа, попередній перегляд і відкладені рядки та підписує своїм іменем.",
    "Both names go into the audit log. The program does not check who is typing, so this is an agreement between people, not a lock. Working alone? Then the regulated policy is not for you: choose business.":
        "Обидва імені потрапляють до журналу аудиту. Програма не перевіряє, хто саме друкує, тож це домовленість між людьми, а не замок. Працюєте самі? Тоді політика regulated не для вас: виберіть business.",
    "Name of the second person": "Ім’я другої людини",
    "Note (optional)": "Примітка (необов’язково)",
    "I have checked it: sign off": "Я все перевірив(-ла): підписати",
    "This run was made by {0}. Someone else has to sign it.": "Цей запуск виконано: {0}. Підписати має хтось інший.",
    "To sign, the second person types their own name.": "Щоб підписати, друга людина вводить своє ім’я.",
    # ---- tables
    "How often each value occurs": "Як часто трапляється кожне значення",
    "Average, median and spread of the numbers": "Середнє, медіана та розкид чисел",
    "Cross-table of two columns": "Перехресна таблиця двох стовпців",
    "A number compared between groups": "Порівняння числа між групами",
    "Month by month": "Помісячно",
    "Which numbers move together (correlation)": "Які числа змінюються разом (кореляція)",
    "Make the table": "Побудувати таблицю",
    "What do you want to see?": "Що ви хочете побачити?",
    "Rows of the table": "Рядки таблиці",
    "Across the top": "Стовпці таблиці",
    "Number to compare": "Число для порівняння",
    "Group by": "Згрупувати за",
    "Date column": "Стовпець із датою",
    "Number to add up": "Число для підсумовування",
    "None: count the rows": "Немає: лише порахувати рядки",
    "Tables and calculations": "Таблиці та обчислення",
    "Counted from the rows that passed every check. Personal columns that are masked are not offered.":
        "Пораховано за рядками, що пройшли всі перевірки. Замасковані персональні стовпці не пропонуються.",
}

# Sentences written by the server (and by the pipeline, for the reasons of a run). Where a sentence carries a value, the value is {0}.
SERVER = {
    # ---- tables
    "Value": "Значення",
    "Count": "Кількість",
    "Percent": "Відсоток",
    "Percent of filled": "Відсоток від заповнених",
    "Running percent": "Накопичений відсоток",
    "Standard deviation": "Стандартне відхилення",
    "Lower quarter": "Нижній квартиль",
    "Median": "Медіана",
    "Upper quarter": "Верхній квартиль",
    "Unusual values": "Незвичні значення",
    "Total": "Усього",
    "Month": "Місяць",
    "Rows": "Рядків",
    "Change, percent": "Зміна, %",
    "Mean": "Середнє",
    "(empty)": "(порожньо)",
    "(all other values)": "(усі інші значення)",
    "only the {0} most frequent or first values are listed; the column has {1}": "показано лише {0} найчастіших або перших значень; у стовпці їх {1}",
    "only the first {0} columns of numbers are shown": "показано лише перші {0} числових стовпців",
    "an unusual value lies more than 1.5 times the middle half's width below or above that half; it is not an error by itself":
        "незвичне значення лежить далі ніж на 1,5 ширини середньої половини нижче або вище неї; саме по собі це не помилка",
    "each percent is of its row": "кожен відсоток обчислено від свого рядка",
    "{0} row(s) with an empty value in one of the two columns are left out": "не враховано рядків із порожнім значенням в одному з двох стовпців: {0}",
    "chi-square {0}, degrees of freedom {1}, p {2}, Cramér's V {3}": "хі-квадрат {0}, ступенів свободи {1}, p {2}, V Крамера {3}",
    "many cells expect fewer than 5 cases, so do not rely on this chi-square test":
        "у багатьох клітинках очікується менше 5 випадків, тому не покладайтеся на цей критерій хі-квадрат",
    "the change is from the month listed above; a month with no rows is not listed":
        "зміна рахується від місяця, вказаного вище; місяці без рядків не показано",
    "1 means the two rise together, -1 that one falls as the other rises, 0 no straight-line link; a link is not a cause":
        "1 означає, що обидва зростають разом, -1 — що одне спадає, коли друге зростає, 0 — прямолінійного зв’язку немає; зв’язок ще не означає причину",
    "a column holds numbers too long to compute exactly":
        "у стовпці є числа, задовгі для точного обчислення",
    "unknown kind of table": "невідомий вид таблиці",
    "clean.csv was changed after the run, so no table is made from it; run the file again":
        "clean.csv змінено після запуску, тому таблиця з нього не будується; запустіть файл ще раз",
    "the cleaned data could not be loaded ({0})": "не вдалося завантажити очищені дані ({0})",
    "choose a column from the list": "виберіть стовпець зі списку",
    "this table needs a column of numbers": "для цієї таблиці потрібен стовпець із числами",
    "this table needs a column of dates": "для цієї таблиці потрібен стовпець із датами",
    "choose two different columns": "виберіть два різні стовпці",
    "the column {0} has {1} different values; a table like this can show at most {2}":
        "у стовпці {0} різних значень: {1}; така таблиця показує щонайбільше {2}",
    "the column {0} covers {1} months; a table like this can show at most {2}": "стовпець {0} охоплює місяців: {1}; така таблиця показує щонайбільше {2}",
    "the cleaned data has no column of numbers": "в очищених даних немає числових стовпців",
    "a correlation needs at least two columns of numbers": "для кореляції потрібно щонайменше два числові стовпці",
    "the cleaned data could not be read": "не вдалося прочитати очищені дані",
    # ---- added in 0.3.0
    "view must be simple or full": "вигляд має бути simple або full",
    "the note must be text of at most 500 characters": "примітка має бути текстом не довше 500 символів",
    "only a draft made on this page can be changed here": "тут можна змінити лише чернетку, створену на цій сторінці",
    "could not save the schema: {0}": "не вдалося зберегти схему: {0}",
    "this run has no cleaned data, or too much of it for an Excel file": "у цьому запуску немає очищених даних або їх забагато для файлу Excel",
    "the Excel file could not be made from this run": "не вдалося створити файл Excel із цього запуску",
    "a value is longer than an Excel cell can hold; use the CSV file": "значення довше, ніж уміщує комірка Excel; скористайтеся файлом CSV",
    "there are more rows than an Excel sheet can hold (1,048,576); use the CSV file":
        "рядків більше, ніж уміщує аркуш Excel (1 048 576); скористайтеся файлом CSV",
    "run has already been signed off": "цей запуск уже підписано",
    "run status is {0}; only PENDING_SIGNOFF runs can be signed off": "стан запуску: {0}; підписати можна лише запуск зі станом PENDING_SIGNOFF",
    "four-eyes rule: the reviewer must be a different person than the one who ran it":
        "правило чотирьох очей: підписати має не та людина, яка робила запуск",
    "results were modified after the run (hash mismatch); refusing to sign off":
        "результати змінено після запуску (не збігається контрольна сума); підпис відхилено",
    "the cleaned data file is missing or was modified after the run; refusing to sign off":
        "файл очищених даних відсутній або змінений після запуску; підпис відхилено",
    "this file ends in .xlsx but is not an Excel workbook (it may be damaged, or another kind of file that was renamed)":
        "файл має закінчення .xlsx, але це не книга Excel (можливо, він пошкоджений або це перейменований файл іншого типу)",
    "this workbook is protected with a password, or is an old .xls file; in Excel remove the password or use Save As, Excel Workbook (.xlsx)":
        "ця книга захищена паролем або це старий файл .xls; в Excel зніміть пароль або скористайтеся «Зберегти як» → «Книга Excel (.xlsx)»",
    "this workbook is too large to read once unpacked; save the sheet as CSV UTF-8 instead (a CSV file can be any size)":
        "ця книга після розпакування завелика для читання; збережіть аркуш як CSV UTF-8 (файл CSV може бути будь-якого розміру)",
    "this Excel workbook could not be read ({0}); open it in Excel, save it again, and retry":
        "не вдалося прочитати цю книгу Excel ({0}); відкрийте її в Excel, збережіть ще раз і повторіть",
    "this Excel sheet could not be read ({0}); open it in Excel, save it again, and retry":
        "не вдалося прочитати цей аркуш Excel ({0}); відкрийте книгу в Excel, збережіть ще раз і повторіть",
    "the sheet {0} could not be read at or just after cell {1} ({2}); open it in Excel, save it again, and retry":
        "не вдалося прочитати аркуш {0}: пошкодження в комірці {1} або одразу після неї ({2}); відкрийте книгу в Excel, збережіть ще раз і повторіть",
    "the sheet {0} could not be read ({1}); open it in Excel, save it again, and retry":
        "не вдалося прочитати аркуш {0} ({1}); відкрийте книгу в Excel, збережіть ще раз і повторіть",
    "the workbook has no visible sheet with data in it": "у книзі немає видимого аркуша з даними",
    "the workbook has several sheets with data; only the first one, {0}, was read (for another one, make it the first sheet, or use --table on the command line)":
        "у книзі кілька аркушів із даними; прочитано лише перший, {0} (якщо потрібен інший, зробіть його першим або скористайтеся --table у командному рядку)",
    "{0} cell(s) hold a formula whose result was never saved (the first is {1} on the sheet {2}); open the workbook in Excel, save it, and try again":
        "комірок із формулою, результат якої не збережено: {0} (перша — {1} на аркуші {2}); відкрийте книгу в Excel, збережіть її та спробуйте ще раз",
    "the first filled row of the sheet must hold a name for every column, and one is empty; delete title rows above the table, or give the column a name":
        "перший заповнений рядок аркуша має містити назву кожного стовпця, а одна порожня; видаліть рядки-заголовки над таблицею або дайте стовпцю назву",
    # settings
    "enter your name (1-80 characters)": "введіть ваше ім’я (1–80 символів)",
    "your name must be text of at most 80 characters": "ім’я має бути текстом не довше 80 символів",
    "choose one of the policies": "виберіть одну з політик",
    "choose a policy": "виберіть політику",
    "theme must be system, light or dark": "тема має бути системною, світлою або темною",
    "language must be system, en or uk": "мова має бути системною, англійською (en) або українською (uk)",
    "the file-size limit (MB) must be a number, or empty to use the policy's own limit":
        "ліміт розміру файлу (МБ) має бути числом або порожнім, щоб діяв ліміт політики",
    "the memory limit (GB) must be a number, or empty to use the policy's own limit":
        "ліміт пам’яті (ГБ) має бути числом або порожнім, щоб діяв ліміт політики",
    "the file-size limit (MB) must be between {0} and {1}": "ліміт розміру файлу (МБ) має бути від {0} до {1}",
    "the memory limit (GB) must be between {0} and {1}": "ліміт пам’яті (ГБ) має бути від {0} до {1}",
    "invalid request": "некоректний запит",
    "the key could not be saved (is the per-user folder writable?)": "ключ не вдалося зберегти (чи доступна для запису папка користувача?)",
    "the saved key could not be removed": "збережений ключ не вдалося видалити",
    "the connection could not be saved (is the per-user folder writable?)": "з’єднання не вдалося зберегти (чи доступна для запису папка користувача?)",
    "the saved connection could not be removed": "збережене з’єднання не вдалося видалити",
    # the key
    "the key must be text": "ключ має бути текстом",
    "enter a key": "введіть ключ",
    "a key is at most {0} characters": "ключ має містити не більше {0} символів",
    "a key has only visible ASCII characters, with no spaces or line breaks (check what you pasted)":
        "ключ містить лише видимі символи ASCII, без пробілів і розривів рядка (перевірте, що ви вставили)",
    # the model connection
    "enter the server address, for example http://127.0.0.1:11434/v1": "введіть адресу сервера, наприклад http://127.0.0.1:11434/v1",
    "that address is not valid (no spaces or line breaks, at most {0} characters)": "ця адреса недійсна (без пробілів і розривів рядка, не більше {0} символів)",
    "start the address with http:// (a server on this computer) or https:// (a remote server)":
        "почніть адресу з http:// (сервер на цьому комп’ютері) або https:// (віддалений сервер)",
    "the address must not contain a user name, password, '?' or '#'": "адреса не має містити імені користувача, пароля, '?' чи '#'",
    "the port in the address is not a valid number": "порт в адресі — не дійсне число",
    "the model name must be text": "назва моделі має бути текстом",
    "the model name has no spaces or line breaks and is at most {0} characters": "назва моделі — без пробілів і розривів рядка, не довша за {0} символів",
    "the LLM base URL must use https (plain http is accepted only for localhost / 127.0.0.1)":
        "адреса мовної моделі має використовувати https (звичайний http дозволено лише для localhost / 127.0.0.1)",
    "The server asked for a key (HTTP {0}). Save the key below, then check again.": "Сервер попросив ключ (HTTP {0}). Збережіть ключ нижче, потім перевірте ще раз.",
    "The server answered, but not at this address (HTTP 404). The address usually ends with /v1.":
        "Сервер відповів, але не за цією адресою (HTTP 404). Адреса зазвичай закінчується на /v1.",
    "The server answered with an error (HTTP {0}).": "Сервер відповів помилкою (HTTP {0}).",
    "The server did not answer within {0} seconds.": "Сервер не відповів протягом {0} с.",
    "Nothing is listening at this address. Is the model server running?": "За цією адресою ніхто не слухає. Чи запущено сервер моделі?",
    "Could not reach the server ({0}). Check the address and your network.": "Не вдалося зв’язатися із сервером ({0}). Перевірте адресу та мережу.",
    "Could not reach the server ({0}).": "Не вдалося зв’язатися із сервером ({0}).",
    "The server answered, but not with a list of models. Is this the right address?": "Сервер відповів, але не списком моделей. Це правильна адреса?",
    "The server is there, but it has no models yet. Download or load one in the server's own app.":
        "Сервер на місці, але в нього ще немає моделей. Завантажте або підключіть модель у власному застосунку сервера.",
    "Connected: {0} model found.": "З’єднано. Знайдено моделей: {0}.",
    "Connected: {0} models found.": "З’єднано. Знайдено моделей: {0}.",
    # choosing and running a file
    "type or paste the full path of a file": "введіть або вставте повний шлях до файлу",
    "use the full path, starting with the drive letter (for example C:\\Users\\you\\file.csv)":
        "вкажіть повний шлях, починаючи з літери диска (наприклад C:\\Users\\you\\file.csv)",
    "that is not a regular file on this computer": "це не звичайний файл на цьому комп’ютері",
    "only {0} files can be used": "можна використовувати лише файли {0}",
    "that file does not look like a data, schema or metrics file": "цей файл не схожий на файл даних, схеми чи метрик",
    "no file window is available on this computer; paste the full path instead": "на цьому комп’ютері немає вікна вибору файлу; натомість вставте повний шлях",
    "a file window is already open; look for it behind this page": "вікно вибору файлу вже відкрито; пошукайте його за цією сторінкою",
    "choose a file from the list": "виберіть файл зі списку",
    "choose a schema from the list": "виберіть схему зі списку",
    "choose a metrics file from the list": "виберіть файл метрик зі списку",
    "run not found": "запуск не знайдено",
    "not found": "не знайдено",
    "proposal not found": "пропозицію не знайдено",
    "metric not found": "метрику не знайдено",
    "this run has no metrics": "у цьому запуску немає метрик",
    "a run is already in progress; wait for it to finish (one at a time keeps memory use predictable)":
        "запуск уже виконується; дочекайтеся його завершення (по одному — щоб використання пам’яті було передбачуваним)",
    "a run is in progress; wait for it to finish, then stop datapipe": "триває запуск; дочекайтеся його завершення, а потім зупиніть datapipe",
    "there is no data folder to put the sample file in": "немає папки даних, куди можна покласти зразок файлу",
    "could not write the sample file: {0}": "не вдалося записати зразок файлу: {0}",
    "a proposal is already being created; wait for it to finish": "пропозицію вже створюють; дочекайтеся, поки це завершиться",
    "could not save the proposal: {0}": "не вдалося зберегти пропозицію: {0}",
    "unexpected internal error ({0}); see the terminal": "неочікувана внутрішня помилка ({0}); дивіться термінал",
    # reviewing a proposal
    "target and source are required": "потрібні ціль і джерело",
    "'{0}' must be a list of column names": "'{0}' має бути списком назв стовпців",
    "'manual' must be a list of {target, source}": "'manual' має бути списком {target, source}",
    "each manual mapping needs a target and a source": "кожне ручне зіставлення потребує цілі та джерела",
    "note must be text of at most 500 characters": "примітка має бути текстом не довше 500 символів",
    "this proposal was already approved by {0}": "цю пропозицію вже схвалено: {0}",
    "this proposal was already rejected by {0}": "цю пропозицію вже відхилено: {0}",
    "a note is required when you override the verification result (including a needs-review item, excluding an accepted one, or mapping by hand)":
        "примітка обов’язкова, коли ви змінюєте результат перевірки (включаєте елемент, що потребує перевірки, виключаєте підтверджений або зіставляєте вручну)",
    "manual mappings cannot be verified: {0}": "ручні зіставлення неможливо перевірити: {0}",
    "the proposal does not name a usable source file": "у пропозиції не вказано придатний вихідний файл",
    "no data folder configured: start the review with --data-dir": "папку даних не налаштовано: запустіть перевірку з параметром --data-dir",
    "source file not found in the data folder(s): {0}": "вихідний файл не знайдено в папці (папках) даних: {0}",
    "the source file could not be read: {0}": "не вдалося прочитати вихідний файл: {0}",
    "a file with this name exists but its content differs from the one the proposal was made from":
        "файл із такою назвою існує, але його вміст відрізняється від того, з якого створено пропозицію",
    "source file not available": "вихідний файл недоступний",
    "this run has no cleaned data": "у цьому запуску немає очищених даних",
    "the cleaned data could not be read for a preview": "очищені дані не вдалося прочитати для попереднього перегляду",
    "the folder could not be opened here; its path is shown on the page": "тут не вдалося відкрити папку; її шлях показано на сторінці",
    # metrics
    "metric query failed: {0}": "помилка запиту метрики: {0}",
    "metric SQL does not parse: {0}": "SQL метрики не розбирається: {0}",
    "a metric must be exactly one statement": "метрика має бути рівно одним запитом",
    "only SELECT/WITH queries are allowed in metrics": "у метриках дозволено лише запити SELECT/WITH",
    # the checks on a proposed pairing and the approval of a mapping
    "source column has no values to verify against": "у стовпці-джерелі немає значень для перевірки",
    "only {0} of values fit the target type/format": "лише {0} значень відповідають цільовому типу/формату",
    "only {0} of its values fit the target type/format (at least {1} are required)": "лише {0} його значень відповідають цільовому типу/формату (потрібно щонайменше {1})",
    "confidence {0} is below {1}": "впевненість {0} нижча за {1}",
    "target must be unique but the source column contains duplicates": "ціль має бути унікальною, але у стовпці-джерелі є дублікати",
    "the target must be unique but this column contains duplicates": "ціль має бути унікальною, але в цьому стовпці є дублікати",
    "several columns fit the target type and the names do not corroborate this pair": "кілька стовпців підходять до цільового типу, а назви не підтверджують цю пару",
    "the names do not look alike: double-check that the meaning is the same": "назви не схожі: уважно перевірте, що значення однакове",
    "{0} malformed item(s) in the provider reply were ignored": "у відповіді постачальника проігноровано пошкоджених елементів: {0}",
    "that column has no values, so the mapping cannot be verified": "у цьому стовпці немає значень, тож зіставлення неможливо перевірити",
    "a target was mapped manually more than once": "одну ціль зіставлено вручну більше ніж один раз",
    "a file column was used for more than one manual mapping": "один стовпець файлу використано більш ніж в одному ручному зіставленні",
    "column {0} is already used by the proposed mapping for {1}: exclude that mapping first": "стовпець {0} уже використано в запропонованому зіставленні для {1}: спершу виключіть це зіставлення",
    "required target columns are not mapped: {0} (review the needs_review items, or fix the mapping by hand)": "не зіставлено обов’язкові цільові стовпці: {0} (перегляньте елементи, що потребують перевірки, або виправте зіставлення вручну)",
    "proposal was already approved by {0}": "пропозицію вже схвалено: {0}",
    "proposal was already rejected by {0}": "пропозицію вже відхилено: {0}",
    "file too large": "файл завеликий",
    "not a mapping proposal": "це не пропозиція зіставлення",
    "only the first {0} files are scanned": "переглядаються лише перші {0} файлів",
    # what stops or warns about a run (pipeline and file reading)
    "file is empty": "файл порожній",
    "file is {0} bytes; policy limit is {1} (raise it with --max-file-mb)": "розмір файлу — {0} байт; ліміт політики — {1} (збільште його параметром --max-file-mb)",
    "the file has {0} rows x {1} columns, which would need about {2} GB of memory; the policy allows {3} GB (raise it with --max-memory-gb if this computer has the RAM, or split the file)":
        "у файлі {0} рядків × {1} стовпців, для яких потрібно приблизно {2} ГБ пам’яті; політика дозволяє {3} ГБ (збільште ліміт параметром --max-memory-gb, якщо на комп’ютері вистачає пам’яті, або розділіть файл)",
    "the file has more than {0} rows x {1} columns, which would need about {2} GB of memory; the policy allows {3} GB (raise it with --max-memory-gb if this computer has the RAM, or split the file)":
        "у файлі понад {0} рядків × {1} стовпців, для яких потрібно приблизно {2} ГБ пам’яті; політика дозволяє {3} ГБ (збільште ліміт параметром --max-memory-gb, якщо на комп’ютері вистачає пам’яті, або розділіть файл)",
    "file contains NUL bytes (binary or UTF-16/32 data); convert to UTF-8 first": "файл містить NUL-байти (двійкові дані або UTF-16/32); спершу перетворіть його на UTF-8",
    "file contains NUL bytes (binary or UTF-16/32 data), the first on line {0}; convert to UTF-8 first":
        "файл містить NUL-байти (двійкові дані або UTF-16/32), перший у рядку {0} файлу; спершу перетворіть його на UTF-8",
    "file is not valid in the expected encoding (default UTF-8), first on line {0}; pass --encoding explicitly":
        "файл не є коректним в очікуваному кодуванні (типово UTF-8), перше місце — рядок {0} файлу; вкажіть --encoding явно",
    "file is not valid in the expected encoding (default UTF-8); pass --encoding explicitly": "файл не є коректним в очікуваному кодуванні (типово UTF-8); вкажіть --encoding явно",
    "this file is UTF-16 or UTF-32 text (for example Excel's Unicode Text); save it as UTF-8 first (in Excel: Save As, CSV UTF-8)":
        "цей файл — текст у UTF-16 або UTF-32 (наприклад, «Текст Unicode» з Excel); спершу збережіть його в UTF-8 (в Excel: «Зберегти як», CSV UTF-8)",
    "this is a compressed archive, not a text file; unpack it first, then choose the unpacked file":
        "це стиснений архів, а не текстовий файл; спершу розпакуйте його, а потім виберіть розпакований файл",
    "this is a gzip-compressed file, not a text file; unpack it first (for example gunzip data.csv.gz), then choose the unpacked file":
        "це файл, стиснений gzip, а не текстовий файл; спершу розпакуйте його (наприклад, gunzip data.csv.gz), а потім виберіть розпакований файл",
    "this is a ZIP-based file (an Excel .xlsx, a Word document or a ZIP archive), not a text file; give an Excel file its .xlsx ending back, and unpack a ZIP archive first":
        "це файл на основі ZIP (Excel .xlsx, документ Word або ZIP-архів), а не текстовий файл; в Excel виберіть «Зберегти як», CSV UTF-8, а ZIP-архів спершу розпакуйте",
    "this is an old Excel or Word file (.xls, .doc), not a text file; in Excel use Save As, CSV UTF-8":
        "це старий файл Excel або Word (.xls, .doc), а не текстовий файл; в Excel виберіть «Зберегти як», CSV UTF-8",
    "this is a SQLite database file, not an SQL text dump; make a dump with: sqlite3 your.db .dump > dump.sql, and choose that":
        "це файл бази даних SQLite, а не текстовий SQL-дамп; створіть дамп командою: sqlite3 your.db .dump > dump.sql, і виберіть його",
    "this is an image, not a table of data": "це зображення, а не таблиця з даними",
    "this is a PDF document, not a table of data; export the table to CSV first": "це документ PDF, а не таблиця з даними; спершу експортуйте таблицю в CSV",
    "this is a Parquet file, which datapipe does not read yet; export it to CSV first": "це файл Parquet, який datapipe поки не читає; спершу експортуйте його в CSV",
    "input is not a regular file: {0}": "вхід не є звичайним файлом: {0}",
    "cannot detect format from extension or content; pass --format": "не вдалося визначити формат за розширенням чи вмістом; вкажіть --format",
    "header contains an empty column name": "заголовок містить порожню назву стовпця",
    "header contains duplicate column names": "заголовок містить однакові назви стовпців",
    "no header row found": "рядок заголовка не знайдено",
    "malformed CSV header: {0}": "пошкоджений заголовок CSV: {0}",
    "malformed CSV near record {0}: {1}": "пошкоджений CSV біля запису {0}: {1}",
    "the file changed while it was being read; run it again once it is finished being written":
        "файл змінився під час читання; запустіть ще раз, коли його запис завершиться",
    "file contains no data rows": "файл не містить рядків даних",
    "no valid rows": "немає коректних рядків",
    "{0} row(s) failed validation and this policy allows none": "рядків, що не пройшли перевірку: {0}, а ця політика не допускає жодного",
    "error rate {0} exceeds policy limit {1}": "частка помилок {0} перевищує ліміт політики {1}",
    "required columns missing from file: {0}": "у файлі бракує обов’язкових стовпців: {0}",
    "unexpected columns not in schema (schema drift): {0}": "неочікувані стовпці, яких немає в схемі (відхилення від схеми): {0}",
    "policy requires a registered, versioned schema (--schema)": "політика вимагає зареєстрованої схеми з версією (--schema)",
    "policy requires sign-off by a second person": "політика вимагає підтвердження другою особою",
    "schema was inferred; review proposed_schema.json, then re-run with --schema (or --accept-inferred to accept it as is)":
        "схему було виведено автоматично; перегляньте proposed_schema.json, потім запустіть ще раз із --schema (або з --accept-inferred, щоб прийняти її як є)",
    "{0} row(s) quarantined and excluded from results": "рядків відкладено й виключено з результатів: {0}",
    "optional column {0} not present in file (treated as empty)": "необов’язкового стовпця {0} немає у файлі (вважається порожнім)",
    "columns not in schema were ignored: {0}": "стовпці, яких немає в схемі, проігноровано: {0}",
    "schema was inferred automatically; PII flags and constraints are guesses": "схему виведено автоматично; позначки персональних даних і обмеження — припущення",
    "file has a header but no data rows": "файл має заголовок, але не має рядків даних",
    "{0} record(s) or header(s) had spaces at the start or end of a value removed before checking (for example ' 5 ' is read as '5')":
        "У записах або заголовках ({0}) прибрано пробіли на початку чи в кінці значення перед перевіркою (наприклад, ' 5 ' читається як '5')",
    "ran out of memory; raise the RAM available, split the file, or lower --max-memory-gb so the run is refused earlier":
        "не вистачило пам’яті; збільште доступну пам’ять, розділіть файл або зменште --max-memory-gb, щоб запуск відхилявся раніше",
    "unexpected internal error ({0}); set DATAPIPE_DEBUG=1 and run again to see the details on screen":
        "неочікувана внутрішня помилка ({0}); задайте DATAPIPE_DEBUG=1 і запустіть ще раз, щоб побачити подробиці на екрані",
}

UK = {**UI, **SERVER}
