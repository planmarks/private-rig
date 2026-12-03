# Local AI

A private page for chat, news, weather, offline Wikipedia, web search and research.

## Install or update (on the Ubuntu laptop)

1. Copy this whole `local-ai` folder to the laptop, for example with a USB stick.
2. Open a terminal in the folder.
3. Run `ollama pull qwen3.5:4b`
4. Run `sudo bash install.sh` and choose a password.
5. Open http://localhost:8080
6. In Options, under Offline libraries, choose what to download.
7. In Options, add your places and describe your news topics.
8. Optional: add keys for more search services.

To open the page from other devices at home, run `sudo bash install.sh --lan`.
This sends your password without encryption on the home network. Never open port 8080 to the internet.

## Obsidian (on the laptop)

1. Install it: `sudo snap install obsidian --classic`
2. Open Obsidian and choose "Open folder as vault".
3. Press Ctrl+L, type `/srv/ai-workspace/knowledge` and open it.

The AI cannot read this vault yet.

## Where things are

| What | Where |
|---|---|
| Your folders | `/srv/ai-workspace` |
| Obsidian vault | `/srv/ai-workspace/knowledge` |
| Saved digests | `/srv/ai-workspace/digests` |
| Saved research | `/srv/ai-workspace/research` |
| Wikipedia | `/srv/ai-library` |
| Program | `/opt/local-ai` |
| Settings, password, search key | `/var/lib/local-ai` |

The program cannot see `knowledge` or `invoices`, because it reads web pages.

## What goes online

- Web search and research: search words go to the search services you turn on in Options. Pages are downloaded from their sites.
- News: feeds and chosen articles are downloaded from their sites. Topic and place names go to your search services only where you turn that on.
- Markets: the symbols you add or search for go to Yahoo Finance. It is free but unofficial, so it may stop working.
- News pictures: the laptop downloads them from the news sites and keeps them for 7 days.
- Weather: the places you choose or search for go to Open-Meteo.
- Chat and Wikipedia questions stay on the laptop.
- Offline libraries are downloaded from Kiwix and its mirrors.
- Chosen models are downloaded from Ollama or Hugging Face.

## Add your own library files

Copy any `.zim` file to `/srv/ai-library`. It appears in Options by itself. Use only files from sources you trust.

## Problems

- Restart: `sudo systemctl restart local-ai`
- See errors: `journalctl -u local-ai -n 50`
- Forgot the password: `sudo rm /var/lib/local-ai/auth.json`, then run the installer again

## Tests

`pip install -r requirements.txt pytest`, then `python -m pytest tests`
