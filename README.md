# Local AI

A private page for chat, news, weather, offline Wikipedia, web search and research.

## Install or update

You need about 20 GB of free disk space. 8 GB of memory is the practical minimum. A graphics card makes it much faster.
The installer checks the computer, suggests an AI model, and offers to install Ollama and download the model.

**Ubuntu, Debian or Linux Mint**

1. Open a terminal in this folder.
2. Run `sudo bash install.sh` and answer the questions.
3. Open http://localhost:8080

**Windows 10 or 11** (new, see the note below)

1. Double-click `install-windows.cmd`. If WSL is missing, it asks to install it, and you restart and run it again.
2. Answer the questions.
3. Start it with the Local AI shortcut. Stop Local AI frees its memory.

On Windows it runs in its own Linux called LocalAI, which is set up to not see Windows files. Everything you save is inside it.
**Deleting LocalAI (`wsl --unregister LocalAI`) deletes your files.** Other Windows programs you run can open files in it.
To only check a Windows computer: `install-windows.cmd -Check`

Macs are not supported.

**After installing:** in Options, describe your news topics, choose offline libraries, and add search keys if you have them.

**Sharing with friends:** `git archive --format=zip -o ../local-ai.zip HEAD` makes a zip of the program. It holds none of your files, passwords or keys.

## Other devices at home (Linux only)

To open the page from other devices at home, run `sudo bash install.sh --lan`.
This sends your password without encryption on the home network. Never open port 8080 to the internet.

## My Space (private files)

Open http://localhost:8081 on the same computer, or click My Space. It has its own password.

- Add files, notes and folders. Search names and the text inside files.
- Deleted files go to the trash first. Text files keep up to 50 earlier versions.
- It runs as a separate program with its own user. The system blocks it from the internet and the home network.
- It opens only on the same computer, also when the rest is opened with `--lan`.
- There is no backup yet. Keep your own copies of important files.

## Obsidian (on Linux)

1. Install it: `sudo snap install obsidian --classic`
2. Open Obsidian and choose "Open folder as vault".
3. Press Ctrl+L, type `/srv/ai-workspace/knowledge` and open it.

My Space shows the same files. No AI model reads them yet.

## Where things are

| What | Where |
|---|---|
| Your folders | `/srv/ai-workspace` |
| Obsidian vault | `/srv/ai-workspace/knowledge` |
| Saved digests | `/srv/ai-workspace/digests` |
| Saved research | `/srv/ai-workspace/research` |
| Wikipedia | `/srv/ai-library` |
| My Space password, search index, earlier versions | `/var/lib/local-private` |
| Program | `/opt/local-ai` |
| Settings, password, search key | `/var/lib/local-ai` |

The main program cannot see `knowledge` or `invoices`, because it reads web pages.

## What goes online

- Web search and research: search words go to the search services you turn on in Options. Pages are downloaded from their sites.
- News: feeds and chosen articles are downloaded from their sites. Topic and place names go to your search services only where you turn that on.
- Markets: the symbols you add or search for go to Yahoo Finance. It is free but unofficial, so it may stop working.
- News pictures: the computer downloads them from the news sites and keeps them for 7 days.
- Weather: the places you choose or search for go to Open-Meteo.
- Chat and Wikipedia questions stay on the computer.
- Offline libraries are downloaded from Kiwix and its mirrors.
- Chosen models are downloaded from Ollama or Hugging Face.

## Add your own library files

Copy any `.zim` file to `/srv/ai-library`. It appears in Options by itself. Use only files from sources you trust.

## Problems

- Restart: `sudo systemctl restart local-ai`
- See errors: `journalctl -u local-ai -n 50`
- Forgot the password: `sudo rm /var/lib/local-ai/auth.json`, then run the installer again. For My Space: `/var/lib/local-private/auth.json`
- My Space cannot open a file: run the installer again to fix its permissions
- My Space errors: `journalctl -u local-private -n 50`

## Tests

`pip install -r requirements.txt pytest`, then `python -m pytest tests`
