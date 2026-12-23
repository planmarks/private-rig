"""What type of platform a website is: known ones by address, others by the tags Maigret gives them. Nothing goes online."""

OTHER = "Other"
KNOWN = {
    "Social media": "Facebook=facebook.com fb.com;Instagram=instagram.com;Threads=threads.net threads.com;X (Twitter)=x.com twitter.com;LinkedIn=linkedin.com;TikTok=tiktok.com;Snapchat=snapchat.com;"
        "Pinterest=pinterest.com;Bluesky=bsky.app bsky.social;Mastodon=mastodon.social mastodon.online;VK=vk.com vk.ru;OK=ok.ru;YouTube=youtube.com youtu.be;Reddit=reddit.com;Tumblr=tumblr.com;"
        "Myspace=myspace.com;Linktree=linktr.ee;Weibo=weibo.com;Clubhouse=clubhouse.com;Rate.ee=rate.ee;Orkut=orkut.com",
    "Chat": "Telegram=t.me telegram.org telegram.me;WhatsApp=whatsapp.com wa.me;Discord=discord.com discord.gg;Skype=skype.com;Slack=slack.com;Signal=signal.org;Viber=viber.com",
    "Forums and blogs": "Medium=medium.com;Gravatar=gravatar.com;About.me=about.me;Quora=quora.com;WordPress=wordpress.com wordpress.org;Blogger=blogger.com blogspot.com;Substack=substack.com;LiveJournal=livejournal.com;"
        "Disqus=disqus.com;Telegra.ph=telegra.ph;Perekool=perekool.ee;Hinnavaatlus=hinnavaatlus.ee;Habr=habr.com;Pikabu=pikabu.ru;Wattpad=wattpad.com;Lemmy=lemmy.world",
    "Games": "Steam=steamcommunity.com steampowered.com;Twitch=twitch.tv;Roblox=roblox.com;Minecraft=minecraft.net namemc.com;Epic Games=epicgames.com;Chess.com=chess.com;Lichess=lichess.org;PlayStation=playstation.com psnprofiles.com;"
        "Xbox=xbox.com xboxgamertag.com;Nintendo=nintendo.com;EA=ea.com;Ubisoft=ubisoft.com ubi.com;Battle.net=battle.net blizzard.com;Riot Games=riotgames.com;Itch.io=itch.io;GOG=gog.com;Rockstar Games=rockstargames.com;"
        "Kongregate=kongregate.com;Newgrounds=newgrounds.com;Speedrun.com=speedrun.com;Fandom=fandom.com;Wargaming=wargaming.net;Faceit=faceit.com;BoardGameGeek=boardgamegeek.com",
    "Music, films and video": "Spotify=spotify.com;SoundCloud=soundcloud.com;Bandcamp=bandcamp.com;Last.fm=last.fm;Mixcloud=mixcloud.com;Vimeo=vimeo.com;Dailymotion=dailymotion.com;Netflix=netflix.com;"
        "Deezer=deezer.com;Tidal=tidal.com;Discogs=discogs.com;Genius=genius.com;Letterboxd=letterboxd.com;IMDb=imdb.com;Trakt=trakt.tv;MyAnimeList=myanimelist.net;Crunchyroll=crunchyroll.com;Smule=smule.com;ReverbNation=reverbnation.com;"
        "Disney+=disneyplus.com;Plex=plex.tv;Rumble=rumble.com;Odysee=odysee.com;Bilibili=bilibili.com",
    "Photos and design": "Flickr=flickr.com;500px=500px.com;Unsplash=unsplash.com;Behance=behance.net;Dribbble=dribbble.com;DeviantArt=deviantart.com;ArtStation=artstation.com;Imgur=imgur.com;Giphy=giphy.com;VSCO=vsco.co;"
        "Canva=canva.com;Figma=figma.com;Adobe=adobe.com;Pexels=pexels.com;Pixabay=pixabay.com;Shutterstock=shutterstock.com;Freepik=freepik.com;Thingiverse=thingiverse.com;Printables=printables.com;Sketchfab=sketchfab.com;Photobucket=photobucket.com",
    "Code and tech": "GitHub=github.com github.io;GitLab=gitlab.com;Bitbucket=bitbucket.org;Stack Overflow=stackoverflow.com stackexchange.com;Hacker News=ycombinator.com;DEV Community=dev.to;CodePen=codepen.io;Replit=replit.com;"
        "Docker Hub=docker.com;npm=npmjs.com;PyPI=pypi.org;Hugging Face=huggingface.co;Kaggle=kaggle.com;Keybase=keybase.io;Pastebin=pastebin.com;Arduino=arduino.cc;Hackaday=hackaday.io hackaday.com;Instructables=instructables.com;"
        "Hackster=hackster.io;LeetCode=leetcode.com;SourceForge=sourceforge.net;Codeberg=codeberg.org;HackerOne=hackerone.com;DigitalOcean=digitalocean.com;Cloudflare=cloudflare.com;Atlassian=atlassian.com atlassian.net;OpenAI=openai.com;Anthropic=anthropic.com claude.ai",
    "Email and cloud": "Google=google.com;Microsoft=microsoft.com live.com outlook.com office.com;Apple=apple.com icloud.com;Yahoo=yahoo.com;Proton=proton.me protonmail.com;Mail.ee=mail.ee;Mail.ru=mail.ru;Yandex=yandex.ru yandex.com;"
        "Dropbox=dropbox.com;Evernote=evernote.com;Notion=notion.so notion.com;LastPass=lastpass.com;1Password=1password.com;Bitwarden=bitwarden.com;Mega=mega.nz mega.io;Mozilla=mozilla.org firefox.com",
    "Work and business": "Upwork=upwork.com;Fiverr=fiverr.com;Freelancer=freelancer.com;Xing=xing.com;CV.ee=cv.ee cvkeskus.ee;Indeed=indeed.com;Glassdoor=glassdoor.com;Trello=trello.com;Asana=asana.com;Zoom=zoom.us;Calendly=calendly.com;"
        "Product Hunt=producthunt.com;HubSpot=hubspot.com;Mailchimp=mailchimp.com;Wix=wix.com;Squarespace=squarespace.com;Weebly=weebly.com;SlideShare=slideshare.net;Issuu=issuu.com;Crunchbase=crunchbase.com;Zone=zone.ee;Veebimajutus=veebimajutus.ee",
    "Money and crypto": "PayPal=paypal.com paypal.me;Revolut=revolut.com;Wise=wise.com;Stripe=stripe.com;Patreon=patreon.com;Ko-fi=ko-fi.com;Buy Me a Coffee=buymeacoffee.com;Kickstarter=kickstarter.com;Indiegogo=indiegogo.com;GoFundMe=gofundme.com;"
        "Venmo=venmo.com;Cash App=cash.app;TradingView=tradingview.com;Coinbase=coinbase.com;Binance=binance.com;Kraken=kraken.com;OpenSea=opensea.io;Swedbank=swedbank.ee;SEB=seb.ee;LHV=lhv.ee;Hooandja=hooandja.ee;Klarna=klarna.com",
    "Shops and adverts": "Amazon=amazon.com amazon.de amazon.co.uk;eBay=ebay.com ebay.co.uk ebay.de;Etsy=etsy.com;AliExpress=aliexpress.com;Alibaba=alibaba.com;Temu=temu.com;Shein=shein.com;Vinted=vinted.com;Yaga=yaga.ee;Osta.ee=osta.ee;"
        "Okidoki=okidoki.ee;Soov=soov.ee;Kaup24=kaup24.ee;Auto24=auto24.ee;KV.ee=kv.ee;City24=city24.ee;Zalando=zalando.com zalando.ee;Gumroad=gumroad.com;Redbubble=redbubble.com;Shopify=shopify.com myshopify.com;ASOS=asos.com;IKEA=ikea.com ikea.ee;Rimi=rimi.ee;Selver=selver.ee;Poshmark=poshmark.com",
    "Learning and books": "Wikipedia=wikipedia.org wikimedia.org;Duolingo=duolingo.com;Goodreads=goodreads.com;Coursera=coursera.org;Udemy=udemy.com;Khan Academy=khanacademy.org;Academia.edu=academia.edu;ResearchGate=researchgate.net;ORCID=orcid.org;"
        "Scribd=scribd.com;Codecademy=codecademy.com;edX=edx.org;Quizlet=quizlet.com;Memrise=memrise.com;Internet Archive=archive.org;Rahva Raamat=rahvaraamat.ee;Apollo=apollo.ee",
    "News": "Postimees=postimees.ee;Delfi=delfi.ee;Õhtuleht=ohtuleht.ee;ERR=err.ee;Äripäev=aripaev.ee;Flipboard=flipboard.com;The Guardian=theguardian.com;New York Times=nytimes.com",
    "Travel, food and sport": "Strava=strava.com;Garmin=garmin.com;Tripadvisor=tripadvisor.com;Airbnb=airbnb.com;Booking.com=booking.com;Couchsurfing=couchsurfing.com;Foursquare=foursquare.com;Yelp=yelp.com;Untappd=untappd.com;AllTrails=alltrails.com;"
        "Komoot=komoot.com;Geocaching=geocaching.com;Fitbit=fitbit.com;MyFitnessPal=myfitnesspal.com;Uber=uber.com;Bolt=bolt.eu;Wolt=wolt.com;Ryanair=ryanair.com;OpenStreetMap=openstreetmap.org;Flightradar24=flightradar24.com;Tallink=tallink.ee tallink.com;Endomondo=endomondo.com",
    "Dating and adult": "Tinder=tinder.com;Badoo=badoo.com;OkCupid=okcupid.com;Bumble=bumble.com;Ashley Madison=ashleymadison.com;OnlyFans=onlyfans.com;Pornhub=pornhub.com;Chaturbate=chaturbate.com;XVideos=xvideos.com;xHamster=xhamster.com;AdultFriendFinder=adultfriendfinder.com;FetLife=fetlife.com",
}
SITES = {host: (name, kind) for kind, text in KNOWN.items() for name, hosts in (x.split("=") for x in text.split(";")) for host in hosts.split()}
TAGS = [  # Maigret gives a site several tags: the first line that fits counts, from the most telling to the vaguest
    ("Dating and adult", "porn erotic webcam dating"), ("Money and crypto", "crypto finance trading fintech nft"), ("Games", "gaming gambling"), ("Music, films and video", "music movies anime streaming"),
    ("Code and tech", "coding hacking"), ("Photos and design", "photo art design 3d stock"), ("Shops and adverts", "shopping classified fashion"), ("Learning and books", "education books reading science research wiki"),
    ("Travel, food and sport", "travel maps geosocial sport cooking"), ("Work and business", "freelance career professional"), ("News", "news"), ("Code and tech", "tech"), ("Social media", "social mastodon lemmy networking"), ("Chat", "messaging"),
    ("Music, films and video", "video"), ("Forums and blogs", "forum discussion blog writing q&a"), ("Work and business", "business"),
]


def which(site, title, tags=()):
    """(name, type) of a website. site: its main address, such as example.ee."""
    if site in SITES:
        return SITES[site]
    has = set(tags)
    return title or site, next((kind for kind, words in TAGS if has & set(words.split())), OTHER)


def breakdown(finds, site_of):
    """The platforms by type, the biggest type first: {count, types: [{name, platforms: [{name, finds}]}]}. finds: accounts of dossier.findings."""
    at = {}
    for f in finds:
        site = "google.com" if f["kind"] == "google" else site_of(f["host"]) if f["host"] else f["title"].lower()
        name, kind = which(site, f["title"], f.get("tags", ()))
        x = at.setdefault(SITES[site][0] if site in SITES else site, {"name": name, "type": kind, "finds": []})
        if x["type"] == OTHER:  # found by two programs, and only one of them knows what it is
            x["type"] = kind
        x["finds"].append({"key": f["key"], "url": f["url"], "with": [b.split(":", 1)[1] for b in f["by"] if not b.startswith("name:")], "mark": f["mark"]})
    types = {}
    for x in at.values():
        types.setdefault(x.pop("type"), []).append(x)
    for rows in types.values():
        rows.sort(key=lambda x: (-len(x["finds"]), x["name"].lower()))
    return {"count": len(at), "types": [{"name": k, "platforms": v} for k, v in sorted(types.items(), key=lambda t: (t[0] == OTHER, -len(t[1]), t[0]))]}
