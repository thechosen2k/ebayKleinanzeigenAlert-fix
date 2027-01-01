# ebayKleinanzeigenAlert - (ebAlert)
Small CLI program that will send you a Telegram message for every new posts on the specific links of the Ebay Kleinanzeigen website. 

No API required - Only URL of the query.

## Install

1. Clone this repository
   ```sh
   git clone https://github.com/vinc3PO/ebayKleinanzeigenAlert
   ```
2. Navigate to the cloned repository
   ```sh
   cd ebayKleinanzeigenAlert
   ```
3. Create a Telegram Bot
   1. Open the chat with [@BotFather](https://t.me/BotFather)
   2. Enter `/newbot`
   3. Enter the name of your Bot (e.g. eBay Kleinanzeigen Bot)
   4. Enter an unique username for your bot (e.g. my_ebay_kleinanzeigen_bot)
   5. Copy the token
4. Get you Telegram Message ID
   1. Open the chat with [@RawDataBot](https://t.me/RawDataBot)
   2. Enter `/start`
   3. Copy the message ID. Either from `message/from/id` or `message/chat/id`. The message ID looks like `417417807`.
5. Set environment variables TOKEN and CHAT_ID. Or put them in `~/.ebalert.env` (one `KEY=VALUE` per line) - this file lives outside the repo, so redeploying the code never touches it. (Hardcoding them directly in `ebAlert/core/config.py` still works but gets overwritten on every code update.)
6. Install the dependencies
   ```sh
   pip install .
   ```
7. Run the `ebAlert` CLI
   ```sh
   python -m ebAlert
   ```

## Usage & Example
* ```ebAlert links [opts] ``` to show, add, remove links
* ```ebAlert links --help ``` to get list of options for the links
  
* ```ebAlert start``` to start receiving notification


* ```ebAlert links -a "https://www.ebay...k0l9354r20"```  This assumes that you just had a look through the web page already, so no notification will be send. 
* Typically, this would be run as a cron job on an hourly basis.

### Web page and block button

`python3 -m ebAlert.webui` serves a page on port 8080 to add, change and delete searches and to manage
blocked listings. Set `WEB_PASSWORD=...` in `~/.ebalert.env` (you get a login form). The same process listens for
the "Nicht mehr zeigen" button under each Telegram message: the listing is then suppressed even if the
seller relists it (same title and location; on Vinted same title and price). Keep it running from cron:

```
* * * * * /usr/bin/flock -n ~/.ebalert-web.lock /bin/sh -c 'cd ~/ebayKleinanzeigenAlert && exec python3 -m ebAlert.webui >> ~/web.log 2>&1'
```

Relisted ads (same title and location within `REPEAT_SUPPRESS_DAYS`, default 30) are not sent again
automatically, unless they got cheaper (sent as price drop). The button is for longer gaps.

After updating the code, run `pkill -f ebAlert.webui`; cron restarts the page with the new code within a minute.

### Vinted (vinted.de)
Paste a normal Vinted search URL from your browser, same as for Kleinanzeigen:

```sh
ebAlert links -a "https://www.vinted.de/catalog?search_text=sony%20wm-ex&status_ids[]=1&price_to=80"
```

* Search text, price range, category (`catalog`) and condition (`status_ids`) filters are translated for Vinted's internal API. Other filters (brand, size, color) are not supported yet; `links -a` prints a warning listing them. Put the brand into the search text instead.
* Results are always sorted newest first. `links -a` prints the API URL and the total hit count so you can check that your filters took effect.
* Vinted has no public API, is protected by Cloudflare and its terms forbid automated access. Requests are anonymous (no login) and go through `curl_cffi` (browser TLS fingerprint; plain `requests` gets a Cloudflare 403 challenge), but your IP can be blocked temporarily. If every Vinted fetch fails for two runs in a row you get a Telegram warning.

## Requirements
* A telegram bot API token and your personal conversation id
* Python 3
* click, requests, bs4 and sqlalchemy (arguably sqlalchemy is a little overkill for that purpose)

## ChangeLog
1.4 -> 1.5
* Update Requirement for requests
* Change Domain Name

1.2 -> 1.4
* Fix change in Ebay class naming

 1.1 -> 1.2
* No price fix (dandud100)
* Updated Readme (nilsreichardt)

 1.0 -> 1.1
* Refactoring
* Removing most of the data added to database as it was not used
* Move to SQLalchemy 1.4
* Adding testing suite
* Better handling of special characters that messed up the telegram message
* Preparing for multiple chat id

 0.6 -> 1.0
* Refactoring.
* Add TOKEN and CHAT_ID taken from environment variable. 
* Fix title and city and distance if so.
* Update telegram message.  

## Future Plans

* add functionality to add links directly via telegram.

## Development Branch

** dev_telegram **
* Bot data stored in the database
* Multibot allowed
* Possibility to choose towards which bot goes which notification
* Docker

## Featured German Tutorial

[![Watch on YouTube:](https://img.youtube.com/vi/lAqDkUdGKy0/mqdefault.jpg)](https://youtu.be/lAqDkUdGKy0)
<br>https://youtu.be/lAqDkUdGKy0
