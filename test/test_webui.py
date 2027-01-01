import json
from unittest import mock

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from ebAlert import main, webui
from ebAlert.core import blocklist
from ebAlert.core.config import settings
from ebAlert.crud import base
from ebAlert.models.sqlmodel import Base, EbayLink, EbayPost

KA = "https://www.kleinanzeigen.de"
AD = KA + "/s-anzeige/vhs-recorder/{}-175-2963"


@pytest.fixture
def sessions(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'db.sqlite'}", future=True)
    Base.metadata.create_all(engine)
    maker = sessionmaker(bind=engine, future=True)
    monkeypatch.setattr(base, "Session_DB", maker)
    monkeypatch.setattr(webui, "_password", lambda: "test-pw")
    monkeypatch.setattr(webui.time, "sleep", lambda s: None)
    monkeypatch.setattr(settings, "CHAT_ID", "42")
    return maker


def item(ad_id, title="VHS Recorder!", price="10 €"):
    return mock.Mock(id=ad_id, title=title, price=price, link=AD.format(ad_id), city="Berlin")


def factory(items, fetched=True):
    return mock.Mock(source="kleinanzeigen", page_fetched=fetched, raw_item_count=len(items),
                     item_list=items, ignored_params=None)


def test_block_key_survives_relisting_but_not_other_places():
    assert blocklist.block_key("VHS  Recorder!", AD.format(1), "10 €") == \
        blocklist.block_key("vhs recorder", AD.format(999), "8 €")
    assert blocklist.block_key("vhs recorder", KA + "/s-anzeige/x/5-175-1111", "10 €") != \
        blocklist.block_key("vhs recorder", AD.format(1), "10 €")


def test_add_search_is_silent_and_validates(sessions):
    db = sessions()
    with mock.patch.object(main, "make_factory", return_value=factory([item(1)])), \
            mock.patch.object(main.telegram, "send_message") as send:
        assert main.add_search(db, "http://evil.example/x")[0] is False
        assert main.add_search(db, KA + "/s-vhs/k0")[0] is True
        assert main.add_search(db, KA + "/s-vhs/k0")[0] is False
        assert main.add_search(db, KA + "/s-vhs/k0", replace_id=1) == (True, "Nichts geändert.")
        send.assert_not_called()
    with mock.patch.object(main, "make_factory", return_value=factory([], fetched=False)):
        assert main.add_search(db, KA + "/s-dvd/k0")[0] is False
    assert len(db.execute(select(EbayLink)).all()) == 1 and len(db.execute(select(EbayPost)).all()) == 1


def test_button_blocks_relisting_and_undo(sessions, monkeypatch):
    monkeypatch.setattr(settings, "REPEAT_SUPPRESS_DAYS", 0)  # test the button on its own
    db = sessions()
    db.add(EbayLink(link=KA + "/s-vhs/k0"))
    db.commit()
    sent = []

    def run(items):
        with mock.patch.object(main, "make_factory", return_value=factory(items)), \
                mock.patch.object(main.telegram, "send_formated_message", sent.append), \
                mock.patch.object(main.healthcheck, "record_run", return_value=None), \
                mock.patch.object(main, "sleep"):
            main.get_all_post(sessions(), telegram_message=True)

    run([item(1)])
    api = mock.Mock()
    press = {"id": "c", "data": "b:1", "from": {"id": 7}, "message": {"chat": {"id": 42}, "message_id": 5}}
    webui.handle_callback(press, api)  # stranger: ignored
    assert not api.called and not blocklist.blocked_keys(sessions())
    webui.handle_callback({**press, "from": {"id": 42}}, api)
    assert api.call_args.kwargs["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "u:1"
    run([item(2)])  # relisted under a new id
    assert [i.id for i in sent] == [1]
    webui.handle_callback({**press, "data": "u:1", "from": {"id": 42}}, api)
    run([item(3)])
    assert [i.id for i in sent] == [1, 3]


def test_web_pages_login_csrf_and_delete(sessions):
    db = sessions()
    db.add(EbayLink(id=1, link=KA + "/s-vhs/k0"))
    db.add(EbayPost(post_id=1, title="<b>x</b>", price="1 €", link=AD.format(1)))
    db.commit()
    client = webui.app.test_client()
    assert client.get("/").headers["Location"] == "/login"
    assert "Falsches" in client.post("/login", data={"password": "nöpe"}).get_data(as_text=True)
    assert client.get("/").status_code == 303
    assert client.post("/login", data={"password": "test-pw"}).status_code == 303
    assert "vhs" in client.get("/").get_data(as_text=True)
    assert "&lt;b&gt;x" in client.get("/posts").get_data(as_text=True)
    assert client.post("/delete/1").status_code == 400  # no csrf token
    token = webui._token("csrf")
    assert client.post("/block/1", data={"csrf": token}).status_code == 303
    assert "&lt;b&gt;x" in client.get("/blocked").get_data(as_text=True)
    assert client.post("/delete/1", data={"csrf": token}).status_code == 303
    assert not sessions().execute(select(EbayLink)).all()


def test_relisted_ads_are_not_sent_again_unless_cheaper(sessions):
    db = sessions()
    db.add(EbayLink(link=KA + "/s-vhs/k0"))
    db.add(EbayPost(post_id=1, title="VHS Recorder", price="10 €", link=AD.format(1)))
    db.commit()
    sent, drops = [], []

    def run(items):
        with mock.patch.object(main, "make_factory", return_value=factory(items)), \
                mock.patch.object(main.telegram, "send_formated_message", sent.append), \
                mock.patch.object(main.telegram, "send_price_drop_message", lambda i, old: drops.append((i.id, old))), \
                mock.patch.object(main.healthcheck, "record_run", return_value=None), \
                mock.patch.object(main, "sleep"):
            main.get_all_post(sessions(), telegram_message=True)

    run([item(2), item(3, title="DVD Player"), item(4, title="DVD Player")])
    assert [i.id for i in sent] == [3] and not drops
    run([item(5, price="8 €"), item(6, price="9 €")])
    assert drops == [(5, 10.0)] and [i.id for i in sent] == [3]
