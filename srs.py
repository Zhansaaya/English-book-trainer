"""Интервальное повторение — упрощённый алгоритм SM-2 (как в Anki/SuperMemo).

Оценки после показа карточки:
    0 — «Не знаю»   → слово показывается снова сегодня, интервал сбрасывается
    3 — «Трудно»    → интервал растёт медленно, лёгкость снижается
    4 — «Хорошо знаю»
    5 — «Легко»     → интервал растёт быстрее
Слово считается выученным, когда интервал достиг LEARNED_DAYS дней.
"""
from datetime import date, timedelta

LEARNED_DAYS = 21
GRADES = {"again": 0, "hard": 3, "good": 4, "easy": 5}


def schedule(progress, grade, today=None):
    """Принимает dict с полями progress и оценку 0–5, возвращает новые значения."""
    today = today or date.today()
    ease = float(progress.get("ease") or 2.5)
    reps = int(progress.get("reps") or 0)
    interval = int(progress.get("interval") or 0)

    if grade < 3:
        reps = 0
        interval = 0                       # повторить сегодня ещё раз
        ease = max(1.3, ease - 0.2)
    else:
        if reps == 0:
            interval = 1 if grade < 5 else 3
        elif reps == 1:
            interval = 3 if grade == 3 else 6
        else:
            factor = ease * (0.8 if grade == 3 else 1.0) * (1.3 if grade == 5 else 1.0)
            interval = max(interval + 1, round(interval * factor))
        reps += 1
        # стандартная формула изменения лёгкости SM-2
        ease = max(1.3, ease + (0.1 - (5 - grade) * (0.08 + (5 - grade) * 0.02)))

    if interval >= LEARNED_DAYS:
        status = "learned"
    elif reps == 0 and grade < 3 and progress.get("status") == "new":
        status = "learning"
    else:
        status = "learning"

    return {
        "ease": round(ease, 2),
        "reps": reps,
        "interval": interval,
        "due_date": (today + timedelta(days=interval)).isoformat(),
        "status": status,
    }


def after_quiz(progress, correct, today=None):
    """Тест тоже влияет на расписание: ошибка — слово возвращается в повторение сегодня."""
    if correct:
        if progress.get("status") == "new":
            return schedule(progress, 4, today)
        return None  # верный ответ в тесте не сдвигает уже назначенное повторение
    return schedule(progress, 0, today)
