from dataclasses import dataclass

from environs import Env


@dataclass
class TgBot:
    token: str  # Токен для доступа к телеграм-боту


@dataclass
class Config:
    tg_bot: TgBot


def load_config(path: str = None) -> Config:
    """Читает переменные окружения (.env) и собирает конфиг бота.

    БД и оплата в текущей демо-версии сознательно не используются —
    здесь только то, что реально нужно для работы бота.
    """
    env: Env = Env()
    env.read_env(path)

    return Config(
        tg_bot=TgBot(token=env('BOT_TOKEN')),
    )
