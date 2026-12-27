from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    "ru": {
        "errors.VALIDATION_ERROR": "Ошибка проверки входных данных.",
        "errors.UNAUTHORIZED": "Требуется авторизация.",
        "errors.INVALID_CREDENTIALS": "Неверный email или пароль.",
        "errors.FORBIDDEN": "Недостаточно прав для выполнения этой операции.",
        "errors.CSRF_INVALID": "Неверный или отсутствующий CSRF-токен.",
        "errors.NOT_FOUND": "Запрошенный ресурс не найден.",
        "errors.CONFLICT": "Конфликт данных.",
        "errors.DUPLICATE_SKU": "Товар с таким артикулом (SKU) уже существует.",
        "errors.DUPLICATE_SLUG": "Запись с таким кодом уже существует.",
        "errors.CATEGORY_NOT_FOUND": "Категория продукции не найдена.",
        "errors.PRODUCT_NOT_FOUND": "Товар не найден.",
        "errors.INVALID_QUANTITY_UNIT": "Для штучной и упаковочной продукции допускаются только целые числа.",
        "errors.INVALID_QUANTITY_PRECISION": "Количество превышает допустимую точность для данного товара.",
        "errors.TENANT_INACTIVE": "Предприятие неактивно.",
        "errors.USER_INACTIVE": "Учетная запись сотрудника отключена.",
        "errors.MEMBERSHIP_NOT_FOUND": "Сотрудник не привязан к активному предприятию.",
        "errors.CUSTOMER_NOT_FOUND": "Клиент не найден.",
        "errors.INVALID_ACCESS_LINK": "Персональная ссылка недействительна или была отозвана.",
        "errors.INVALID_STEP_UP_PIN": "Неверный PIN-код подтверждения.",
        "errors.STEP_UP_REQUIRED": "Для просмотра финансовой информации требуется дополнительная проверка PIN-кодом.",
    },
    "kk": {
        "errors.VALIDATION_ERROR": "Енгізілген деректерді тексеру қатесі.",
        "errors.UNAUTHORIZED": "Авторизация талап етіледі.",
        "errors.INVALID_CREDENTIALS": "Email немесе құпиясөз қате.",
        "errors.FORBIDDEN": "Бұл әрекетті орындауға құқығыңыз жеткіліксіз.",
        "errors.CSRF_INVALID": "CSRF-токен жарамсыз немесе жоқ.",
        "errors.NOT_FOUND": "Сұралған ресурс табылмады.",
        "errors.CONFLICT": "Деректер қайшылығы.",
        "errors.DUPLICATE_SKU": "Мұндай артикулы (SKU) бар өнім бұрыннан бар.",
        "errors.DUPLICATE_SLUG": "Мұндай коды бар жазба бұрыннан бар.",
        "errors.CATEGORY_NOT_FOUND": "Өнім санаты табылмады.",
        "errors.PRODUCT_NOT_FOUND": "Өнім табылмады.",
        "errors.INVALID_QUANTITY_UNIT": "Дана және қаптама өнімдері үшін тек бүтін сандар рұқсат етіледі.",
        "errors.INVALID_QUANTITY_PRECISION": "Саны осы өнімнің рұқсат етілген дәлдігінен асады.",
        "errors.TENANT_INACTIVE": "Кәсіпорын белсенді емес.",
        "errors.USER_INACTIVE": "Қызметкер тіркелгісі өшірілген.",
        "errors.MEMBERSHIP_NOT_FOUND": "Қызметкер белсенді кәсіпорынға тіркелмеген.",
        "errors.CUSTOMER_NOT_FOUND": "Клиент табылмады.",
        "errors.INVALID_ACCESS_LINK": "Жеке сілтеме жарамсыз немесе кері қайтарылған.",
        "errors.INVALID_STEP_UP_PIN": "Растау PIN-коды қате.",
        "errors.STEP_UP_REQUIRED": "Қаржылық ақпаратты көру үшін PIN-кодпен қосымша растау қажет.",
    },
}


def translate(key: str, locale: str = "ru") -> str:
    lang = locale if locale in MESSAGES else "ru"
    return MESSAGES[lang].get(key) or MESSAGES["ru"].get(key) or key
