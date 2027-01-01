"""Blocked listings. Sellers relist the same article with a new ad id, so blocking goes by content."""
import re
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ebAlert.ebayscrapping.ebayclass import parse_price
from ebAlert.models.sqlmodel import EbayBlock, EbayPost


def block_key(title: str, link: str, price: str) -> str:
    title = " ".join(re.sub(r"\W+", " ", (title or "").lower()).split())
    # Kleinanzeigen ad links end in /<ad id>-<category id>-<location id>: the location tells two
    # sellers with the same title apart and survives price changes.
    location = re.search(r"/\d+-\d+-(\d+)/?$", link or "")
    if location:
        return f"{title}|{location.group(1)}"
    # Vinted links carry neither seller nor location; title alone ("VHS") would block far too much.
    return f"{title}|{price}"


def recent_listings(db: Session, days: int) -> dict:
    """key -> lowest price of everything seen in the last `days`. A relisted ad is stored again,
    so an article that keeps being relisted stays known."""
    seen = {}
    if days <= 0:
        return seen
    since = datetime.utcnow() - timedelta(days=days)  # the date column is UTC
    query = select(EbayPost.title, EbayPost.link, EbayPost.price).where(EbayPost.date >= since)
    for title, link, price in db.execute(query):
        remember(seen, block_key(title, link, price), parse_price(price or ""))
    return seen


def remember(seen: dict, key: str, price) -> None:
    old = seen.get(key)
    seen[key] = price if old is None else old if price is None else min(old, price)


def blocked_keys(db: Session) -> set:
    return set(db.execute(select(EbayBlock.key)).scalars())


def block(db: Session, title: str, link: str, price: str) -> None:
    key = block_key(title, link, price)
    if key not in blocked_keys(db):
        db.add(EbayBlock(key=key, title=title, link=link))
        db.commit()


def unblock(db: Session, key: str) -> None:
    db.execute(delete(EbayBlock).where(EbayBlock.key == key))
    db.commit()
