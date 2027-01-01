import sys
from random import uniform
from time import sleep
from urllib.parse import urlsplit

import requests
from sqlalchemy.orm import Session

from ebAlert import create_logger
from ebAlert.core import blocklist, healthcheck
from ebAlert.core.config import settings
from ebAlert.crud.base import crud_link, get_session
from ebAlert.crud.post import crud_post
from ebAlert.ebayscrapping import ebayclass, vintedclass
from ebAlert.ebayscrapping.ebayclass import parse_price
from ebAlert.models.sqlmodel import EbayLink
from ebAlert.telegram.telegramclass import telegram

log = create_logger(__name__)

try:
    import click
    from click import BaseCommand
except ImportError:
    log.error("Click should be installed\npip install click")


@click.group()
def cli() -> BaseCommand:
    pass


@cli.command(help="Fetch new post and send telegramclass notification.")
def start():
    """
    loop through the urls in the database and send message
    """
    print(">> Starting Ebay alert")
    with get_session() as db:
        get_all_post(db=db, telegram_message=True)
    print("<< Ebay alert finished")


@cli.command(options_metavar="<options>", help="Add/Show/Remove URL from database.")
@click.option("-r", "--remove_link", 'remove', metavar="<link id>", help="Remove link from database.")
@click.option("-c", "--clear", is_flag=True, help="Clear post database.")
@click.option("-a", "--add_url", 'url', metavar='<URL>', help="Add URL to database and fetch posts.")
@click.option("-i", "--init", is_flag=True, help="Initialise database after clearing.")
@click.option("-s", "--show", is_flag=True, help="Show all urls and corresponding id.")
def links(show, remove, clear, url, init):
    """
    cli related to the links. Add, remove, clear, init and show
    """
    # TODO: Add verification if action worked.
    with get_session() as db:
        if show:
            print(">> List of URL")
            links = crud_link.get_all(db)
            if links:
                for link_model in links:
                    print("{0:<{1}}{2}".format(link_model.id, 8 - len(str(link_model.id)), link_model.link))
            print("<< List of URL")
        elif remove:
            print(">> Removing link")
            if crud_link.remove(db=db, id=remove):
                print("<< Link removed")
            else:
                print("<< No link found")
        elif clear:
            print(">> Clearing item database")
            crud_post.clear_database(db=db)
            print("<< Database cleared")
        elif url:
            print(">> Adding url")
            print("<< " + add_search(db, url)[1])
        elif init:
            print(">> Initializing database")
            get_all_post(db)
            print("<< Database initialized")


def make_factory(link: str, session: requests.Session = None):
    if "vinted." in urlsplit(link).netloc:
        return vintedclass.VintedItemFactory(link, session=session)
    return ebayclass.EbayItemFactory(link, session=session)


ALLOWED_HOSTS = {"www.kleinanzeigen.de", "kleinanzeigen.de", "www.vinted.de", "vinted.de"}


def add_search(db: Session, url: str, replace_id: int = None):
    """Add (or, with replace_id, change) a search. Current hits are stored silently so that
    only listings appearing afterwards are sent. Returns (ok, message)."""
    url = url.strip()
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc not in ALLOWED_HOSTS:
        return False, "Nur https-Such-URLs von kleinanzeigen.de oder vinted.de."
    existing = crud_link.get_by_key(key_mapping={"link": url}, db=db)
    if existing:
        # no refetch on an unchanged edit: it would mark not-yet-sent listings as known
        return (True, "Nichts geändert.") if existing.id == replace_id else (False, "Diese Suche gibt es schon.")
    link_model = db.get(EbayLink, replace_id) if replace_id else None
    if replace_id and not link_model:
        return False, "Suche nicht gefunden."
    factory = make_factory(url)
    if not factory.page_fetched:
        return False, "Seite konnte nicht abgerufen werden, nichts gespeichert. Bitte URL prüfen und erneut versuchen."
    crud_post.add_items_to_db(db=db, items=factory.item_list)
    if link_model:
        link_model.link = url
        db.commit()
    else:
        crud_link.create({"link": url}, db)
    message = f"Gespeichert. {len(factory.item_list)} aktuelle Treffer als bekannt gemerkt."
    ignored = getattr(factory, "ignored_params", None)
    if ignored:
        message += f" Achtung, nicht unterstützte Filter: {', '.join(ignored)}."
    return True, message


def get_all_post(db: Session, telegram_message=False):
    # plain tuples: the web page may delete or change a search while this run is going
    links = [(link.id, link.link) for link in crud_link.get_all(db=db)]
    blocked = blocklist.blocked_keys(db)
    # read before the loop, i.e. without the posts this run is about to store
    seen = blocklist.recent_listings(db, settings.REPEAT_SUPPRESS_DAYS)
    repeats = 0
    if links:
        session = requests.Session()
        stats = {}  # source -> [total, failed, empty]
        for link_id, link in links:
            print("Processing link - id: {} - link: {} ".format(link_id, link))
            post_factory = make_factory(link, session=session)
            source_stats = stats.setdefault(post_factory.source, [0, 0, 0])
            source_stats[0] += 1
            if not post_factory.page_fetched:
                source_stats[1] += 1
            elif post_factory.raw_item_count == 0:
                source_stats[2] += 1
            new_items, price_drops = crud_post.add_items_to_db(db=db, items=post_factory.item_list)
            if telegram_message:
                for item in new_items:
                    key = blocklist.block_key(item.title, item.link, item.price)
                    if key in blocked:
                        continue
                    price = parse_price(item.price)
                    if key not in seen:
                        telegram.send_formated_message(item)
                    elif price is not None and seen[key] is not None and price < seen[key]:
                        telegram.send_price_drop_message(item, seen[key])
                    else:
                        repeats += 1
                    if settings.REPEAT_SUPPRESS_DAYS > 0:
                        blocklist.remember(seen, key, price)
                for item, old_price in price_drops:
                    if blocklist.block_key(item.title, item.link, item.price) not in blocked:
                        telegram.send_price_drop_message(item, old_price)
            sleep(uniform(0, settings.REQUEST_DELAY_MAX))
        print(f">> {repeats} relisted ads not sent again")
        for source, (total, failed, empty) in stats.items():
            alert = healthcheck.record_run(source, total, failed, empty)
            if alert:
                telegram.send_message(healthcheck.alert_text(alert[0], source, failed, total, empty, alert[1]))


if __name__ == "__main__":
    cli(sys.argv[1:])
