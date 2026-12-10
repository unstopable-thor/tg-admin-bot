from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DigestKind = Literal["weather", "traffic", "holidays", "moto_news", "world_news"]

DIGEST_KINDS: tuple[str, ...] = ("weather", "traffic", "holidays", "moto_news", "world_news")

DIGEST_TITLES: dict[str, str] = {
    "weather": "Погода Москвы и МО",
    "traffic": "Пробки в Москве",
    "holidays": "Праздники сегодня",
    "moto_news": "Мото-новости",
    "world_news": "Мировые новости за сутки",
}

DIGEST_DEFAULT_TIMES: dict[str, str] = {
    "weather": "07:00",
    "traffic": "08:00",
    "holidays": "09:00",
    "moto_news": "10:00",
    "world_news": "19:00",
}

DEFAULT_CITIES: list[str] = [
    "Москва",
    "Подольск",
    "Химки",
    "Мытищи",
    "Балашиха",
    "Одинцово",
]

MOTO_FEEDS: list[str] = [
    "https://mototeamrussia.blogspot.com/feeds/posts/default?alt=rss",
    "https://www.rideapart.com/rss/news/all/",
    "https://www.youtube.com/feeds/videos.xml?channel_id=UC8pYaQzbBBXg9GIOHRvTmDQ",
]
WORLD_FEEDS: list[str] = [
    "https://tass.com/rss/v2.xml",
    "https://www.interfax.ru/rss.asp",
    "https://feeds.bbci.co.uk/news/world/rss.xml",
]


class DigestSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    cities: list[str] = Field(default_factory=lambda: list(DEFAULT_CITIES), max_length=12)
    feeds: list[str] = Field(default_factory=list, max_length=12)
    max_items: int = Field(default=5, ge=1, le=10)
    custom_prompt: str = Field(default="", max_length=2000)
    include_sources: bool = True

    @field_validator("cities")
    @classmethod
    def _clean_cities(cls, values: list[str]) -> list[str]:
        result: list[str] = []
        for value in values:
            name = value.strip()
            if name and name not in result:
                result.append(name[:80])
        return result[:12]

    @field_validator("feeds")
    @classmethod
    def _clean_feeds(cls, values: list[str]) -> list[str]:
        result: list[str] = []
        for value in values:
            url = value.strip()
            if url.startswith(("http://", "https://")) and url not in result:
                result.append(url[:1000])
        return result[:12]


def default_digest_settings(kind: str) -> DigestSettings:
    if kind == "weather":
        return DigestSettings(cities=list(DEFAULT_CITIES))
    if kind == "moto_news":
        return DigestSettings(feeds=list(MOTO_FEEDS), max_items=5)
    if kind == "world_news":
        return DigestSettings(feeds=list(WORLD_FEEDS), max_items=7)
    return DigestSettings()


DEFAULT_DIGEST_SETTINGS: dict[str, dict] = {
    kind: default_digest_settings(kind).model_dump(mode="json") for kind in DIGEST_KINDS
}
