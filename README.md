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

**One task at a time, or several.** Chat, My Space and Engineering each have the setting **How AI tasks run** (Chat:
Options, Models and memory; My Space: Settings, AI; Engineering: Settings).

- *One model, one task at a time* (the start setting, for 8 GB of memory): the three programs take turns, also with each
  other. Before a model loads, the others are let go: other AI models, speech recognition and the voice. A model that
  cannot fit is refused with a message.
- *Several at once*: for computers with a lot of memory. Up to 3 jobs in Chat run side by side and models stay loaded.

If memory still runs out, Ubuntu stops the AI model first and not your browser. To see if that happened:
`journalctl -b | grep -iE "oom|killed process" | tail -20`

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

## Engineering (projects)

Open http://localhost:8083 on the same computer. The My Space password opens it (copied once, at the first install).

- **Projects:** start one from a description, documents (PDF, Word, EPUB, text) and pictures. Each project is an
  ordinary folder in `/srv/ai-workspace/engineering`, which you can open in a file manager, an editor or Claude Code.
- **Documentation:** the AI always writes README, TECHNICAL, ROADMAP, BOM.csv, TESTING and OPEN_QUESTIONS. First it
  decides which others the project needs (ELECTRONICS, FIRMWARE, SOFTWARE, MECHANICAL, SAFETY) and says why; you see that
  list before anything is written and can tick or untick each one. A LiPo charger with no microcontroller gets no
  FIRMWARE.md, for example. A file you changed yourself is never written over.
  - Numbers come from datasheets: the AI uses the checked facts of the datasheets the project uses (see Datasheets) and
    must mark any other part's values "(to check)". Part numbers written without a datasheet are listed afterwards.
  - Passages from the Library and My Space are found by shared words, so the AI first checks each is really about the
    project; the others are left out.
  - A file cut off at the model's length limit is continued; if it still ends early, it says so at the cut. A file
    where the model argued with itself ("Wait… Actually…") is written again.
  - TESTING, SAFETY and README are reviewed for dangerous instructions (such as shorting a battery to test it). The
    ones found are rewritten and listed at the end of the file; any that remain get a warning at the top.
  - The project page shows these checks after each run.
- **Datasheets:** one shelf for every project, for the parts you use again and again. Copy PDFs into
  `/srv/ai-workspace/engineering/Datasheets` (subfolders are fine) or add them on the Datasheets page. Each is read
  once; the AI takes its key facts (limits, pins, how to set values, the typical circuit) and keeps a fact only if its
  quote is found in the datasheet and the numbers match. A project uses the datasheets whose part it names, the ones
  the AI picks for it, and the ones you choose; "Not for this project" takes one away. "Get the datasheet" in the KiCad
  tab puts the PDF on the shelf too.
  CLAUDE.md tells Claude Code what the project is: run `claude` in the project folder to hand the work on.
- **Files:** Markdown and BOM tables are shown readable. Edit any text file, or ask the AI to change it: its version is
  only a proposal until you save it. Earlier versions are kept in the project's `.eng/versions`.
- **Chat:** per project. It reads the project's files, the Library and the My Space folders you allow in Settings
  (Documents, Projects, Work, Notes, Portfolio; never About me, Companies, Inbox or Essays).
- **Settings:** a model for each job (chat, documentation, pictures, code), how much it reads at once, and model
  downloads from Ollama or Hugging Face (`hf.co/<user>/<repo>:Q4_K_M`). Pictures are read only when a picture model is
  chosen (for example qwen2.5vl or gemma3).
- It runs as its own user (`aieng`) with no internet and no access to your private folders. Deleted projects can be
  restored until you delete them for good.
- **KiCad** (install it with `sudo bash install.sh --kicad`): each project can have a KiCad project in `kicad/`. Work in
  KiCad as usual; the KiCad tab reads the files between commands and lists what you changed by hand, and the AI sees that.
  - The AI proposes a schematic from the documentation, or a change you describe. It chooses parts only from KiCad's own
    libraries, with their real pins; parts or footprints that do not exist are left out and listed. You see the
    proposal and apply it, or not. Connections are short wires to named net labels, so your own drawing stays as it is.
  - Before each change a copy is kept (Undo puts it back). KiCad itself loads every changed file; a file it cannot load
    is never left behind. Nothing is changed while the file is open in KiCad.
  - KiCad's checks (ERC for the schematic, DRC for the board, with the schematic compared), and "Ask the AI about these".
  - The board from the schematic: new parts are placed beside the board with their connections, parts you placed keep
    their place, and an outline is drawn the first time. You place and route in KiCad.
  - Files for ordering: schematic PDF, BOM, netlist, Gerber and drill files in one zip, placement file, and a picture
    (the picture needs a screen, so it may be missing on a computer without one). They go to `kicad/out`.
  - Search KiCad's parts and footprints, add a part to the schematic, and get a part's datasheet onto the datasheet
    shelf, where the AI reads it. The first use indexes the libraries (a minute or two, once).
  - Circuit checks, on every AI proposal before it is applied and on the schematic whenever KiCad's check runs: parts
    that join a supply straight to ground (an inductor, fuse or 0 Ω resistor, or a diode pointing from the supply to
    ground), nets with one pin, open inputs, an open exposed pad, values that list choices ("SS34 or SS14") instead of
    one part, and footprints without a pad for every pin. For an open pin, the sentence about it from the part's
    datasheet on the shelf is shown. A proposal with errors is applied only if you choose "Apply anyway". The checks
    look at connections only: they do not check values such as a charge current, so compare those with the datasheet.
  - Parts that KiCad's library does not have go into the shared `Libraries` folder next to the projects, for every
    project, in three ways:
    - **Drawn by the AI from a datasheet** on your shelf: a box symbol from the datasheet's checked pins, with one of
      KiCad's own footprints for the package (ESOP-8 becomes SOIC-8-1EP, for example). It is marked as drawn by the AI.
    - **From LCSC by its number** (C25804): the online check helper fetches the part from EasyEDA's library, and the
      converter easyeda2kicad (AGPL-3.0) turns it into a KiCad symbol and footprint here. No 3D model yet.
    - **Imported from a zip** you downloaded yourself (SnapMagic/SnapEDA, Ultra Librarian, Mouser/SamacSys need an
      account, so the AI cannot fetch from them): its symbols (new or old KiCad format), footprints and 3D models.
    - Whole KiCad libraries (.kicad_sym files and .pretty folders) can also be copied into the folder.
    - Every added part is checked: each pin against its footprint's pads, and against the datasheet's pins when the
      shelf has the datasheet. KiCad loads every changed library; one it cannot load is put back. Projects that use
      these parts get entries in their own KiCad library tables, so KiCad finds them when the files are opened.
  - Not yet: simulation, automatic routing.
- **3D models** (install OpenSCAD with `sudo bash install.sh --cad`): in a project's 3D models tab, describe a part
  with its sizes. The AI writes OpenSCAD code, OpenSCAD makes the shape, and you see it in a viewer you can turn with
  the mouse or the arrow keys. Export STL downloads it for your slicer.
  - Change it three ways: the sizes at the top of the code show as fields (changing them runs OpenSCAD again, no AI);
    ask the AI for a change; or edit the code. The code and STL are in the project's `cad/` folder, and the code's
    earlier versions in `.eng/versions`.
  - If OpenSCAD reports an error, the error goes back to the AI, up to three tries.
  - Every model is checked the same way: its size, its volume, whether its surface is closed (slicers need that), and,
    when your description names sizes like 80 x 50 x 30 mm, whether the model has them.
  - Safety: OpenSCAD's language cannot write files or reach the internet. Code that would read files (include, use,
    import, surface) is refused before it runs, and each run is limited in memory, time and file size.
  - For a device with a KiCad board, the AI is told the board's size and mounting holes.
  - **3D from a picture** (install with `sudo bash install.sh --shapes`, about 3.5 GB): choose *Free shape* and a picture
    from the Art tab or from the computer. TripoSR makes a shape from it, with the longest side you give. It is for
    figures and models to look at: the back is guessed, and other sizes are not exact, so use the code way for parts
    that must fit. It runs on the processor, because it wants about 6 GB of graphics memory. *Quick* uses less memory.
  - Pick the model for 3D code in Settings ("3D models: OpenSCAD code"), or for one project in its 3D models tab. Ubuntu's OpenSCAD (2021) can take minutes for
    rounded shapes; newer OpenSCAD versions are used with their much faster engine automatically.
- **Firmware** (install PlatformIO with `sudo bash install.sh --firmware`, or `--firmware=esp32,stm32` for some chip
  families: esp32, stm32, pico, avr; all four, with their debuggers, take about 5 GB): in a project's Firmware tab, choose the board (ESP32,
  ESP32-S3, ESP32-C3, STM32 Blue Pill, Black Pill, Nucleo-F401RE, Raspberry Pi Pico, Arduino Uno or Nano). The
  `firmware/` folder becomes a PlatformIO project you can also open in VS Code.
  - Describe what the firmware should do. The AI writes it from the project's documents and the microcontroller's
    connections on the schematic. It is built; build errors go back to the AI, up to three tries. Or edit the code and
    press Save and build.
  - Every build is checked, whoever wrote the code: each pin the code uses against the schematic (and the wired pins
    it does not use), the ESP32 family's flash, input-only and start-up pins, RAM and flash use, and the compiler's
    warnings.
  - Upload over USB (or an ST-Link for STM32), then watch what the board prints on the serial port, and ask the AI
    about it.
  - Engineering has no internet, so only the libraries that come with each framework (Arduino, ESP-IDF) can be used.
    This program writes `platformio.ini` itself before every build (changes there are replaced), and code that
    includes files from outside the firmware folder, or libraries that run build scripts, are not built.
  - With `--firmware`, Engineering may use USB serial ports and USB devices (for probes), and nothing else of the
    hardware.
  - **Debug** (in the Firmware tab): with a debug probe, step through the code on the chip. Press a line number for
    a breakpoint, then Start debugging: a debug build is loaded and stops at the start of the program. Continue,
    Pause, Step over, into and out; the call stack, the variables and the expressions you watch are shown, and the
    AI can say why it stopped there. Probes: ESP-PROG for the ESP32 DevKit (it takes GPIO 12–15), the chip's own USB
    for ESP32-S3 and C3 (or an ESP-PROG), an ST-Link for STM32, a Raspberry Pi Debug Probe for the Pico. Chips have
    few breakpoints (ESP32: 2). Upload again afterwards: the debug build is slower. Not for the Arduino Uno and Nano.
  - **Crashes, without a probe**: when an ESP32 crashes ("Guru Meditation Error", a stack overflow, the watchdog, a
    brownout), the serial output shows it. The Debug section says what kind of crash it is, turns the backtrace into
    functions and lines of your code (from the last build), and the AI explains it.
  - Not yet: Raspberry Pi (Linux) programs.
- **Scan** (the Scan page at the top): measure a real part from photos.
  - Print the scan sheet (Get the scan sheet) at 100%, actual size: its check line must measure 100 mm. Lay the part
    between the four black squares and photograph it from straight above, the whole sheet in the picture. Put the
    photo on the Scan page (on a phone, the button opens the camera).
  - The squares give true sizes, whatever the angle and distance: OpenCV finds them, straightens the photo, and finds
    the part's outline and its holes. The page shows what it found, with the size, and about how accurate it is
    (about ±0.5–1 mm with a good phone photo). Check important sizes with calipers.
  - A second photo with the part lying on its side gives the height, or type the height.
  - Put it in a project (a new one, or one there is): the photos and a sizes note go into `sources/`, and with the
    height and OpenSCAD (`--cad`), a 3D model of the outline raised to the height is made, with width, depth and
    height you can set to what calipers say. Press Read for the vision model to describe the photos.
  - Light parts on white paper are hard to see: put dark paper under them. Shapes that are not flat (a curved top,
    side holes) are not measured; the model is only the outline.
- **Art** (a project's Art tab): logos, pictures and renders, kept in the project's `art/` folder.
  - Logos: the AI draws them as SVG, so they are sharp at any size and the name is spelled right. Up to three
    different ideas at once. Download as SVG or PNG, or edit the SVG. Every SVG is cleaned before it is kept: only
    drawing, no scripts, links, outside pictures or fonts.
  - Renders: in the 3D models tab, choose the colour and background, then Save as a picture.
  - Each project can have its own model for logos and for pictures: choose them at the top of each part.
  - Pictures and mockups (install with `sudo bash install.sh --images`, about 8.7 GB) through stable-diffusion.cpp, with
    Z-Image Turbo (4-bit: better, slower) or SD-Turbo (a quick draft, best at 512 × 512, free for private use and small
    companies under Stability AI's community licence). A bar shows the percent done and the time left, with a rough
    preview after each step. Describe the picture; the AI can add the project's details to the description. "Make it
    look real…" in the 3D models tab starts from a render, so the shape stays close to the design. On the GTX 1650 a
    picture takes about 1–3 minutes, and the chat models are set aside meanwhile (the model needs about 6.5 GB of
    memory while it draws, so nothing else large can run then).
  - The pictures are made by a helper of its own, `local-ai-images` (port 8084, this computer only): it has the
    graphics card and the model, but no files and no internet, and only Engineering may use it.
- Later: PCB debugging (when the hardware is here).

## Obsidian (on Linux)

1. Install it: `sudo snap install obsidian --classic`
2. Open Obsidian and choose "Open folder as vault".
3. Press Ctrl+L, type `/srv/ai-workspace/knowledge` and open it.

My Space shows the same files.

The menu at the top of My Space: **Ask**; **Browser** for your files (All, Inbox, Personal, Business, Trash); **Tools** for
Contacts, Calendar, To-do, Reminders, Notes, Topics, Documents, Home, Markets, Fitness, My Maps, Incognito and Invoices; **Chat**; the cog for Settings; and the lock.
**All** also shows how many folders and documents you have and how much room they take (hidden files and the trash are not
counted).

## Ask about your files

Open My Space and click **Ask**. Choose **Personal**, **Business** or **Both**, then write a question.

- Code finds matching passages, and only those go to the AI model. Every answer lists its files.
- The model runs on this computer. My Space refuses Ollama's cloud models, because they would send text away.
- On the My Space page, questions and answers are not saved. In a saved chat they are: see below.
- Simple counts and lists, such as "How many clients do we have?", are counted by code, not by the model.
- Scans, photos and files in Inbox are not used.

## Settings, companies and invoices

In My Space, **Settings** (the round cog at the top) holds your personal details and your companies. Each company has its own folder in
`knowledge/business` with its documents, portfolio, clients, sent invoices and received invoices.

- **Export CV** makes a PDF from your education, experience and skills. It is saved in `knowledge/me/CV`.
- **Invoices**: choose a company and a client, add services, then Export PDF. Sent PDFs go to `Invoices sent/<year>`.
- Numbers are year, month and five digits. Each month starts at 10001. A number is never used twice.
- Prices take a comma or a point for cents, such as `0,5`. `10,800` is refused because it is unclear.
- Companies not registered for VAT never charge it. Over 40 000 EUR a year, the program asks first. This is only a reminder.
- The details are kept in `.company.json` and `.invoices.json` in the company folder. Do not edit or delete these.

## Changes by asking

In Ask, in My Space in Chat, or in Auto, you can write for example:

- "Add grandma Mari Tamm to my contacts, her phone is +372 5555 1234"
- "Add dentist next Tuesday at 9:30 to my calendar"
- "Add bread and butter to my shopping list and mark milk as done"
- "Remind me to call grandma tomorrow at 10"
- "I bought 2 ETH on Kraken at 3000"
- "I had two eggs and toast for breakfast", "I weigh 81.5 kg today" or "My vitamin D was 62 nmol/L"
- "Add client Mets OÜ to Firm OÜ, reg 12345678, email info@mets.ee"
- "Make an invoice for Mets OÜ: 3 hours of design at 40 €"
- "Change invoice 20261210001: the price is 45 €" or "Change the last invoice for Mets OÜ"
- "Add a portfolio entry: Bakery website, I was the designer"

The model only fills in the fields. If something needed is missing, it asks. For a portfolio entry, say you don't have
the rest and the blanks become "not provided". Say "cancel" to stop.

Nothing is saved until you click the button on the card (**Save contact**, **Add to calendar**, **Save** for a list, **Set reminder**, **Save** for a buy or a sale, **Add client**, **Make invoice**, **Save changes** or **Save entry**).
Invoices also have **Preview**. In Chat only a click saves: a typed "yes" works only on the My Space page, so the chat
program can never change your files. A changed invoice keeps its number and its month; the old PDF is kept in
`Invoices sent/<year>/Replaced`.

## Contacts

My Space has a **Contacts** tab: first and last name, company, relationship, birthday, personal and work emails, phone
numbers, address and social profiles. A birthday without the year is fine (write 03-12). Birthdays in the next 30 days
show at the top.

**Import** takes a vCard file (.vcf) from a phone or from Google Contacts (Export, then vCard), a Google or Outlook CSV,
or an Excel file. People you already have, with nothing new, are skipped.
From iCloud: at icloud.com open Contacts, click one contact, press Ctrl+A, then the gear or share icon, **Export
vCard** (on a Mac: Contacts, select all, File, Export, Export vCard). A vCard file can be up to 100 MB because iCloud puts
the photos in it; photos are not kept. Birthdays saved without a year and company cards come through as they should.

The details are kept in `About me/.contacts.json`, and My Space writes `About me/Contacts.md` from them, so Ask and Chat
can answer "What is Jaan's phone number?" or "Whose birthday is in March?". Counts and lists ("How many contacts do I
have?") are counted by the program, not the model. To add someone by asking, see above: the model asks once for the
details you didn't give, and asking to add someone you already have adds the new details to them.

## Calendar

My Space has a **Calendar** tab: a month at a time, with the chosen day's events below it. An event has a name, a day
(or several days), start and end times or all day, a place, notes, and can repeat every day, week, month or year.
Birthdays from Contacts show up by themselves. On a phone the days show dots instead of names.

**Import from Google Calendar:** in Google Calendar open Settings, then Import and export, then Export. Unzip the file and
import the .ics in My Space. My Space cannot go online, so changes made in Google later need a new import; events you
already have are skipped. Events that ended over a year ago are left out. Repeats that are not a plain "every day, week,
month or year" (such as every second week) come in as their first time only, with a note.

Ask and Chat answer "What's on my calendar?" with an exact list of the next 90 days, and can answer "Am I busy
tomorrow?" from it. Adding an event by asking works like the other changes above: it asks for the time once (say "all
day" if there is none), shows what else you have that day, and saves only when you click **Add to calendar**.

## To-do lists

My Space has a **To-do** tab with as many lists as you like, such as Shopping or Home. Type an item and press Enter; tick
it when it's done. Done items go to the bottom, and **Clear done** removes them. An item can have a due day and a note.
Items with a due day show in the Calendar with a dashed outline, and overdue ones are marked.

Ask and Chat answer "What's on my shopping list?" or "Show my to-do lists" with the exact open items. By asking you can
add items, tick them off and take them off a list, several at once. Naming a list you don't have makes it. Nothing
changes until you click **Save** on the card.

## Notes

My Space → Tools → **Notes**. **New note** gives a title, tags and the text; the date and time are added when you
first save it and stay the same after changes. In the text, **Heading** and **Body** set the line you are on, and
**Link** (or Ctrl+K) turns the selected words into a link; without a selection the address itself is added. **Remove
link** takes it off. Ctrl+S saves. Pasted text comes in plain. Links open in a new tab when you read the note (Ctrl+click
while writing). Tags are separated with commas; click a tag above the list to see only those notes, or search.

**Checkbox** turns the lines you are on into a to-do list inside the note. Enter adds the next checkbox, Enter on an
empty one (or Backspace at its start) goes back to text, and Ctrl+Enter ticks it while writing; you can also click the
box. When you read a note, ticking a box saves at once and changes only that box in the file.

Each note is a Markdown file in the **Notes** folder (`# Title`, `## ` headings, `[words](address)` links, `- [ ]` / `- [x]` checkboxes, and the date
and tags at the top), so Obsidian shows the same notes, older versions are kept, and **Delete** moves a note to the
Trash. Notes written in Obsidian are listed too; their date is the file's date until you save them here.

Ask, and Chat through My Space, read your notes: "List my notes tagged house" or "How many notes do I have?" get the
exact list from the program, and questions such as "What did the roofer quote in my house notes?" are answered from
the notes' text, with the notes as sources. A source opens in Notes.

Ask (and Chat) can also change a note: "Add Vodka and Champagne under Drinks in New Year's Dinner Menu", "Tick passport
in my packing note" or "Take roast out of Food in my dinner menu note". Name the note (its title, or the file name such
as `Menu.md`). The model only reads which note, which part and which items; the program finds the part (a heading, or a
line such as `Drinks:`), puts new lines after the list already there in the same style (checkboxes if the note uses
them), and shows a card. Nothing changes until you click **Save to note**; the older version is kept. If it can't find
the note, the part or an item, it asks instead of guessing.

**People in notes.** Type `@` (or click **Person**) and pick someone from Contacts: they show as a chip, and clicking it
opens their contact. In the file it is `[@Tristan Tamm](contact:…)`, so the link keeps working after you edit the
contact (Obsidian shows it as a link that goes nowhere). When Ask reads a note, it also gets what Contacts knows about
the people linked in it, so "What's Tristan's number from my call note?" works.

**Reminders and events from a note.** "Make a reminder from my note about calling Tristan" or "Put the call from my
Call Tristan note in my calendar": Ask finds the note (by its title, or the one whose title matches your words best),
reads it, and fills in the card. The reminder or event gets "From note: …" and the linked people's phone and email in
its own notes. If no note is clearly meant, it is made from your words only.

**New notes from Ask and Chat.** "Make a note to send an email to Tristan about the contract" (or "Take a note: …")
shows a card with the title, tags, people and text. People are matched to Contacts by the program: a match becomes a
link with their email and phone below the text, two matches (two Maris) are asked about, and a name not in Contacts
stays plain text. **Save note** makes it, dated as usual. Local AI cannot send the email itself: My Space has no
internet.

**Links to files.** Type `[[` (or click **File**) and pick a file or another note. Click the link to open it. Links made in
Obsidian (`[[Name]]`) work too.

## Topics

My Space → Tools → **Topics**. A topic gathers files, notes, people, places, books and projects about one thing, such as
House renovation or Taxes 2026. They stay where they are and are never changed, and one thing can be in many topics.

- **New topic** gives a name and a few words about it. **Add files and more** finds files, people, places, Library books
  and Incognito findings by name. **Why** adds a few words under a file, such as "the quote we chose". **Remove** takes it
  out of the topic, not off the computer.
- **Sub-topics:** open a topic and click **New sub-topic**, or choose "Sub-topic of" when you make or edit one. A
  sub-topic can have its own sub-topics. Asking about a topic also reads its sub-topics.
- **Map:** switch from **List** to **Map** at the top. Big circles are topics, thick lines lead to their sub-topics, small
  shapes are what is in them (the shape is the kind of thing), and each main topic has its own colour. Dashed lines are
  files you linked, dotted ones are links in a text. Drag, zoom, search, show one topic only, click something to see what
  it is connected to, and double-click to open it.
- **Where to choose topics besides files:** next to each person in Contacts, in a place's window and in the ⋯ menu of a
  map in My Maps, next to each finding in Incognito (never for passwords), with **Topics** next to a book in Chat's
  Library, and at the top of an Engineering project. In the Library and Engineering that part is My Space's own window, so
  it must be unlocked there once, and those programs never learn the names of your topics.
- From a file: click **Topics** next to it in the file list, or **Add to a topic** when it is open. You can make a new
  topic there too. An open file or note also shows what links to it.
- **Moving or renaming** a file or folder in My Space puts the links to it right, in topics and in every Markdown file. The
  older version of each changed file is kept. Moved outside My Space (in a file manager, for example), the file shows as
  not found in the topic: **Find it** lets you pick it again.
- **Ask:** choose the topic beside Personal, Business and Both, or click **Ask about this topic**. Then only its page, its
  files and the notes that link to it are read, never files in the Inbox. In Chat (through My Space), say the word topic and its name:
  "What does the roofer ask in my House renovation topic?" "List the files in my House renovation topic" gets the exact
  list, without the model.

Each topic is a Markdown page in the **Topics** folder, with its files as links under `## Files`, so Obsidian shows the
same. You add files yourself: the AI does not sort anything into topics. A sub-topic has a `parent:` line at its top.
Ask reads the text of Library documents that are in a topic, but not `.zim` files, nor the files of Engineering projects:
of a project it knows only the name.

## Linked files and quotes

Any two things can be linked: an invoice to its price offer, one book to another, a contract to a person.

- Open a file and click **Link to a file**. You can say why they belong together, and keep a passage from either of them:
  mark the words with the mouse. The link shows on both. Click the passage to see it in its place.
- **Suggest links** asks the AI which of your files belong with this one. It only suggests: you choose which to keep, and
  those are marked "Suggested by the AI". Its model is **Suggesting which files belong together** in Settings.
- **Quote** in the note editor puts a passage from a file or a Library document into the note, with a link to where it is from.

The links are kept in a readable note, `About me/Connections.md`. Moving or renaming a file in My Space keeps them right.

## Origin: obtained, created by you, or created by AI

Files, contacts, map items, Library documents and Engineering files have an **Origin**: **Obtained**, **Created by me** or
**Created by AI**. My Space fills it in where it can tell (an upload is obtained, a note you write is yours, a note
written by Ask is AI's) and writes "(assumed)" until you choose. The box **Any origin** above the file list, and in the
Library, shows only one kind. Offline libraries (`.zim`) and Incognito findings are always obtained.

To-dos, reminders, calendar, markets, fitness and chats have no origin of their own, only the files they are kept in.
Contacts and places you had before this was added start as Created by me; change the ones that are not.

## Markets (your investments)

My Space has a **Markets** tab for what you own: stocks, funds, crypto, metals, cash on a platform, and things with your
own value (a flat, a private fund). For each one: the amount, the platform (Revolut, Kraken, LHV…) and, if you like, the
average buy price.

- **Totals** in one main currency (EUR to start; change it at the top right), today's change, and gain or loss since
  bought. Click a platform's tile to see only its holdings, and the bar shows the split between stocks, crypto, cash and so on.
- **Charts**: 1 month to 5 years of what today's holdings would have been worth, and **Recorded**: your real total, saved
  once a day while Markets is open. Click a holding for its own price chart, and for **Bought more**, **Sold** or **Edit**.
- **Import from a platform** mirrors a broker or an exchange: export its list of holdings as CSV or Excel, choose the
  file and name the platform. It reads columns such as Symbol, Name, Quantity, Average price and Currency (ISIN works
  too). Importing again replaces what that platform had, so My Space matches it. Crypto such as BTC becomes BTC-USD,
  and money such as EUR becomes cash.
- **Crypto wallets**: click **Add a wallet**, name it and paste its public address (from the wallet app's Receive). My
  Space reads what it holds and keeps it as that wallet's holdings, with prices. It reads the wallets again when Markets
  is opened and they are older than 12 hours, and with **Refresh prices**; **Wallets** lists them with **Read now**.
  - `0x` + 40 characters (Metamask, Brave, OKX, Coinbase Wallet…): Ethereum, BNB Chain, Arbitrum, Optimism, Base,
    Polygon and Avalanche, for each network's coin and well-known tokens (USDT, USDC, DAI, WETH, WBTC, LINK, UNI, SHIB,
    CRO, POL, ARB, OP). Other tokens there are not shown.
  - `0x` + 64 characters: Aptos (APT, and tokens with a CoinGecko price). Sui is not read.
  - Bitcoin (`bc1…`, `1…`, `3…`): only that one address. A Bitcoin wallet uses many, so the total may be short.
    Lightning money (Phoenix) is not on the blockchain and cannot be seen.
  - Solana: SOL, USDC and tokens with a CoinGecko price. Tron (`T…`): TRX and USDT.
  - Exchange deposit addresses (Bybit, Binance…) show nothing: the coins move into the exchange. Use **Import from a
    platform** for exchanges. Venom and TON addresses are not read.
  The amount comes from the blockchain, so Bought more and Sold are not offered for these; Edit keeps a buy price.
  Tokens without a Yahoo price are priced by CoinGecko, and the charts use today's price for them.
  A recovery phrase or a private key is refused and never saved.
- **Asking**: "I bought 2 ETH on Kraken at 3000", "I sold 5 Apple shares", "I now have 12 NVDA on Revolut". A card
  shows what will change, and only its button saves. "How is my portfolio doing?" and "List my investments" are
  answered from the exact numbers.

Your amounts and totals never leave My Space. Prices come from Yahoo Finance through the online check helper, which
gets only the symbols. With no internet, the last known prices are shown and marked as old. Investments.md in About me
lists the holdings for search, without prices.

## Documents

My Space has a **Documents** tab (under Tools) for two jobs. The AI model on this computer does the writing; nothing is
sent online, and the original file is never changed: results are new files next to it.

**Review.** Choose a document (Word, PDF, ODT, text or Markdown) or upload one, and a checklist: General, Contract,
CV, Letter or email, Report, or your own under **Checklists** (one question per line).
- Code checks first, without the AI: dates that do not exist, leftover placeholders and blanks, a word written twice.
- The AI then reads the document about 3 pages at a time. Each point it makes must quote the words it is about. Code
  looks for each quote in the document and leaves the point out if it is not there, so made-up feedback is dropped.
- One more pass looks at the outline of the whole document: an overall summary, and missing or misplaced parts.
- The review is saved as `<name> – review.md`. For Word files you can also get `<name> – reviewed.docx`, a copy with
  each point as a comment in the margin at the quoted words, to step through in Word.
- A long document takes a few minutes. You can leave the page; **Stop** ends it without saving. Scanned PDFs have no
  text to read yet.

**Fill a template.** Mark the fields in a Word file (.docx or .dotx):
- `{{client_name}}` for a value. The same field can be in many places, also in tables, headers and footers.
- `{{summary | 2 sentences about the job}}` for text the AI writes, with what to write.
- Word content controls with a title or tag work too.

Choose the template and, for each field, where its value comes from: your own details, a company or client from
Settings, a contact, today's date, typed by you, or written by the AI. Guesses come from the field names (`client_name`,
`company_reg`, `date`, `my_email`…), and your choices are remembered for each template. The AI gets only your notes
and the other fields, and leaves a field empty rather than make something up. You see every value with its source
before **Make the filled copy** writes `<template> – filled.docx`; empty fields are shown in red. A table row that
repeats once per item is not supported yet.

The model for both is chosen in Chat's **Options → Model for each part of My Space → Documents**.

## Home (Home Assistant)

My Space → Tools → **Home** connects to your Home Assistant on the home network. It imports your automations and
scripts, shows what each one does in plain words (written by code from its settings, not by the AI), and runs them.

1. In Home Assistant, open your profile → Security → **Long-lived access tokens** → Create token. Reading what each
   automation does needs an administrator's token.
2. My Space is closed off from every network, so allow Home Assistant's address once. On the laptop, with the number
   Home Assistant shows under Settings → System → Network:

   ```bash
   sudo local-ai-home 192.168.1.50
   ```

   Only that one address is allowed; nothing else, and still no internet. My Space restarts, so log in again.
   `sudo local-ai-home off` closes it. Names such as `homeassistant.local` cannot be used, only the number. If Home
   Assistant runs on the same computer, use `127.0.0.1:8123` and skip this step.
3. In **Home**, enter the address and the token, then **Connect and import**. The token stays in My Space; it is never
   shown on the page or to the AI.

Each item has **Run**, and automations have **Switch on/off**. Before running, Home checks that it still exists and is
switched on. Home Assistant normally skips an automation's conditions ("Only if") when it is run by hand; Home checks
them unless you untick that under **Details**. **Sync now** brings the list up to date after you change things in
Home Assistant.

**Ask**: write what you want, such as "turn on the evening lights". The AI picks one item from your list, says why,
and shows **Run**; it never runs anything itself. Items that can unlock, open, disarm or change heating, and items
whose steps could not be read (written in YAML files), are hidden from the AI until you untick **Hidden from the AI**,
and running them asks again in red. **Recent** shows what ran, when, and whether the AI found it.

Not yet: making or changing automations, controlling single devices, voice, and messages coming back from Home
Assistant. The model is chosen in Chat's **Options → Model for each part of My Space → Home**.

## Fitness

My Space has a **Fitness** tab in four parts. Everything stays on the computer: the AI model here reads photos and
reports, and nothing is sent online.

- **Food**: log each meal, with a photo if you like. **Estimate calories and nutrients** asks the model for each food's
  calories, protein, carbs, fat, fibre, sugar and salt; check and correct them before saving. The day shows totals
  against your **Daily goals**, and bars show the last 14 days. Reading photos needs a model that can see pictures
  (qwen3.5 models and gemma3:4b can); without one, write what you ate instead.
- **Lab tests**: 30 tests, from albumin and glucose to vitamin D, ferritin and the blood count. **Read a lab report**
  takes a PDF or a photo of the report; the model copies the results, and you check them before they are saved. Or
  **Add results** by hand. Each test shows its history as a chart, with the typical adult range shaded. A range
  printed on your report is used instead. Values in other units (mg/dL, ng/mL) are converted for the chart.
- **Body**: weight, HRV baseline, resting heart rate baseline, body fat %, lean body mass and VO2 max, each with a chart
  and the change over the last 30 days.
- **Records**: doctor visits, diagnoses, prescriptions, vaccinations and so on, with notes and attached files.

Asking works too: "I had two eggs and toast for breakfast", "I weigh 81.5 kg today", "My ferritin was 45 on Monday".
A card shows what will be saved. "Show my lab results", "List my body measurements" and "How many calories did I eat
today?" are answered from the saved numbers. Photos and reports are kept in About me/Health; Food diary.md, Lab
results.md, Body metrics.md and Medical records.md in About me list everything for search.

The typical ranges are only a guide and this is not medical advice: ask your doctor about your results.

## My Maps

**Tools → My Maps** in My Space is your own offline map, like Google My Maps, in a dark style. It works without
internet: the map and the road data are kept on the computer.

- **First:** open **Map settings**, find a country (for example Estonia) and click **Add**. Its map is downloaded, then its
  road data, and then the road routes are built. That takes a while; you can use My Space meanwhile. Add more countries
  the same way, remove them with **Remove**, and get the newest map with **Update all to the newest map**. Big countries
  (such as Russia or the USA) get less detail, so they fit; a state or province of them can be added instead.
- **Search:** type an address, street, town or a named place (a shop, café, school) in the box on the map, for example
  `Narva mnt 7 Tallinn` or `Pärnu`. Short forms (mnt, tn, pst) and letters without accents work. Coordinates such as
  `59.437, 24.753` work too, and so do the names of your own places. Pick a result to go there, then **Save as place**
  or **Route from here**. While you draw, a result is added instead: into the empty route stop, the place's spot, the
  circle's middle or the area's next corner. Search works without internet: it is made from the road data of your
  countries. If you added a country before search existed, open **Map settings** and click **Make address search**.
- **Place:** click **📍 Place**, then the map. Give it a name, a note, a color and an icon. Drag the pin to move it.
- **Route:** click **🛣️ Route**, then type an address in **Start** and **Destination**, or click the map. **+ Add stop**
  adds a stop on the way, before the destination; **↑** reorders, **×** removes, **⇅ Reverse** turns the route around.
  Choose **Car**, **Bike** or **Walk** for a route along real roads (with distance, time and directions), or
  **Straight line**. Between two stops up to three ways are offered: step through them with **‹ ›**, pick one in the
  list, or click a grey line on the map. The chosen way is saved. Drag stops on the map to move them. Routes between
  countries need the road data of each.
- **Area:** **⬠ Area** draws a shape, a click for each corner. **◯ Circle** draws a circle: click the middle, then the
  edge, or type the radius. The size inside is shown.
- Click anything on the map or in the list to see it, and **Edit** to change or delete it. Keep several maps (⋯ next
  to the map name): for example Trips and Favourite places.
- **Groups:** click **+ New group** (or choose **New group…** in the Group list while editing) and put places, routes,
  areas and circles into groups, for example Shops, Friends and Trips. Tick or untick a group to show or hide it on the
  map; that is remembered. Click a group's name to fold it (**Collapse groups** folds them all), and its ⋯ to rename it, move it up or down, or delete it
  (what was in it stays, in no group). Things in no group are under **Not in a group**, which can be hidden too.

Your places, routes and areas are kept in About me, with a readable note, `My maps.md`, so Ask can use them. The map
files are in My Space's own folder (`/var/lib/local-private/maps`), not with your files. Road routes need Python 3.12 or
newer (Ubuntu 24.04 or newer); on older systems maps, places, areas and straight lines still work.

## Reminders and notifications

My Space has a **Reminders** tab: what to do, a day and a time, and it can repeat. Reminders show in the Calendar too.
Asking works as well: "Remind me to call grandma tomorrow at 10". If you give no time, it is 9:00 and the card says so.

When something is due, it appears under the **bell**:

- a reminder at its time (**Done** on a repeating one moves it to the next time),
- an event a set time before it starts (15 minutes unless you change it; all-day events in the morning),
- birthdays from Contacts, and to-dos due today, at a morning time you choose,
- **daily check-ins**: at the times you set (8:00 to start with), a short summary of the day.

Each one can be **Done**, or snoozed for 10 minutes, an hour, or until tomorrow morning. Change the times in the
Reminders tab, under Notifications. Things from more than 12 hours ago (for example while the computer was off) are not
brought up, except reminders.

The bell is in My Space's header, and in Chat's header on this computer. In Chat it is a small My Space frame: Chat
cannot read what is in it. It needs My Space to be unlocked in that tab; click the grey bell to unlock. The bell checks
every half minute while a page is open.

**On the desktop:** a small program, `local-ai-notify`, runs in your Ubuntu session and shows normal Ubuntu
notifications, also with the browser closed. A click opens the page.

- From My Space: reminders, events, birthdays, to-dos and check-ins. In the Reminders tab, under Notifications, choose
  to show the title, only what kind it is, or nothing. Notes, places and the day's summary are never shown.
- From Chat: finished answers, news digests, Geonews and downloads, unless you are looking at the page. Choose which in
  Options, Dashboard and alerts. The text of an answer is never shown.
- It has one key for Chat and another for My Space, in `/etc/local-ai-notify`, which only you can read. Chat cannot see
  My Space's key. Nothing leaves the computer.
- It starts when you sign in. Look at it with `systemctl --user status local-ai-notify`. To turn it off:
  `systemctl --user mask --now local-ai-notify`

Where it is not running (Windows, for example), the browser can still show pop-ups while a tab is open: turn them on in
the same two places.

## Chat's home screen

**Customise** (on the home screen, or in Options, Dashboard and alerts) chooses which tiles show, their order and their
width: clock, weather now, calendar, your day from My Space, markets and news.

## Today on Chat's home screen

On this computer, Chat's home screen shows **your day** from My Space: today's events, reminders and to-dos (with
**Done** buttons), overdue to-dos, and what is coming up in the next days. Like the bell, it is a My Space frame that
Chat cannot read, and it needs My Space unlocked in that tab (click **Unlock My Space**). It updates every minute.

A to-do list can sit there too, with tick boxes and an add box. In the To-do tab choose **Show on Chat home**, or ask:
"Show my shopping list on the home screen" (or "take it off the dashboard"). A card asks before it changes.
To hide the whole box, use Chat's Options.

## My Space in Chat

Choose **My Space** below the message box, or let Auto choose it. The answer appears in a frame that belongs to My Space.
The chat program cannot read inside it. It works only on the computer itself. Type the My Space password only on the
page at port 8081. When My Space asks you for missing details, your next message in Auto goes to My Space too.

## Engineering in Chat

Choose **Tools → Engineering** below the message box, and type or say what you want in your own words. The chat model of
Engineering's Settings turns it into steps. Everyday phrases ("show my projects", "compile it") and commands (`/help`
lists them) work at once, without the model.

- One message can hold several steps: "Start a project for a desk lamp with an ESP32 and write code that fades it in". Each
  step that changes something has its own **Run**; if one fails or you click Cancel, the ones after it do not run.
- The next message can build on the last: "now put it on the board". If something is missing, such as which board, it asks.
- Saying "yes" shows the **Run** button again; only a click runs something. "Never mind" drops what waits.
- It also works in the avatar view: the panel shows below the face. Activity shows what Engineering is doing (working,
  waiting for another AI task, waiting for Run), but not what you asked or what it answered.

The answer appears in a frame that belongs to Engineering, so the chat program cannot read it or click its buttons. It
works only on the computer itself. The first time, click **Unlock Engineering** and type the password in the tab that opens.

- Looking runs at once: `/projects`, `/open name`, `/status`, `/ask question`, `/erc`, `/drc`, `/stop`.
- Anything that changes files, deletes, uploads to a board or runs a program shows what it will do and a **Run** button
  first: `/new`, `/describe`, `/delete` (to Deleted), `/restore`, `/read`, `/plan`, `/docs`, `/setup board`, `/firmware`,
  `/build`, `/upload port`, `/monitor seconds`, `/board`, `/outputs`, `/3d name: request`, `/logo`, `/picture`,
  `/datasheets`, `/lcsc C-number`.
- Commands work on the open project, which stays open between chats. Long work (a build, documents) shows its progress
  and then a short result; the full result is on the Engineering page at port 8083.
- A saved chat shows what each answer showed, without its Run buttons.

## Geonews (news on a world map)

Open **Tools → Geonews** in the top menu and press **Update**. It reads the same news feeds and keeps only events that match your
topics and places in Options. Reports of the same event from different outlets are put together. The first time takes a
while, because the AI reads every event twice: first for the facts and the place, then to compare the outlets. Events
appear on the map as they are done. Next time, events it has already read are kept, so updates are quicker.

| On the map | Means |
|---|---|
| Filled dot | The exact place is known, such as a port or a building |
| Ring and outline | Only the city is known; its outline is coloured |
| Coloured country | Only the country is known |

Stronger colour means more reports. Scroll or use + and − to zoom, drag to move, and **World** to see everything.
Click an event, on the map or in the list, to see:

- what happened, from all the reports, and where
- who is affected the most, who gains and who loses
- how the event is portrayed, the general media consensus and the leaning behind it
- each report, with the publication's leaning and how the article is written (your own notes about outlets from Options are shown too)
- **Check markets**: big moves in stock indexes, oil, gold, Bitcoin, the main currencies, the country's own currency and
  your own symbols, from 4 hours before the first report to 4 hours after. A move near an event does not prove the event caused it.
- possible hashtags. These are the AI's guess, not measured, with links that search Bluesky.

Opinions about outlets and writing are the AI's, so read them with care. In Chat, choose **Geonews** (or Auto) and ask,
for example, "What is happening in Ukraine?". It answers from the map, and makes the map first if there is none yet.
You can pick the AI model for Geonews in Options. The map is saved in `/var/lib/local-ai/geonews`.

## Several requests in one message

In **Auto**, one message can ask for up to 3 things, such as *What's the weather like today and what should I wear?*
Each one is done in turn with its own tool, and a later one can use the answers before it (the clothes follow the
forecast). The answer names each tool that was used, such as *Weather + Chat*, and its parts are separated by a line.

- If the order matters and your message does not show it, the AI asks which to do first. Answer, and it does them in
  that order.
- A part for My Space is answered in My Space's own window, below the other answers.
- Research is never started from a mixed message; send it on its own with **Research** chosen.
- When you choose a tool yourself (not Auto), the whole message goes to that tool, as before.

## Models for each job

In **Options → Model for each tool** each job can use its own model. Two of them split a bigger job in two:

- **Choosing news stories** rates the headlines (short, simple work: a small, quick model such as `qwen3.5:2b` does
  well). **News digest** then summarises the chosen stories (a stronger model shows here).
- **Geonews media comparison** compares how outlets report each event, the hardest job in the program. It runs in the
  background, so a bigger, slower model is fine. **Geonews map** does the rest.

Both start as the same model as before, so nothing changes until you choose. The graphics card holds one model at a
time, but each job does all its choosing first and then all its summaries, so a split costs one model swap of a few
seconds, not one per story.

**Models from Hugging Face.** In **Options → Downloaded models → From Hugging Face**, paste a model's address from
huggingface.co and choose **Look up**. It lists the sizes the model comes in, marks the ones too big for the graphics
card, and Ollama downloads the one you choose. Only GGUF models work (search for the name with GGUF at the end); models
that need a Hugging Face sign-in, or are split into several files, are not offered.

**Options → Model for each part of My Space** does the same for My Space: Ask answers, Ask saving what you write
(clients, invoices, events, meals and more), Fitness food estimates, Fitness lab reports, Documents and Home. Each starts as *Same as
Ask*. This panel is My Space's own page in a frame, so Chat never sees My Space's settings; unlock My Space to use it,
and it shows only on the computer itself. Food and lab report photos need a model that can read pictures: if the
chosen one cannot, another downloaded one that can is used.

## Saved chats

A chat is saved when you send a second message. Click the arrow on the left edge of the chat page to open **History**, to continue or delete it.
Chats are in `/var/lib/local-ai/chats`. Answers from My Space are kept by My Space in `/var/lib/local-private/answers`, and
the chat program cannot read them. After you delete a chat, My Space deletes its answers the next time you use it in Chat.

## Where things are

| What | Where |
|---|---|
| Your folders | `/srv/ai-workspace` |
| Obsidian vault | `/srv/ai-workspace/knowledge` |
| Saved digests | `/srv/ai-workspace/digests` |
| Saved research | `/srv/ai-workspace/research` |
| Offline libraries and added documents | `/srv/ai-library` |
| Search index of the documents | `/var/lib/local-ai/library.db` |
| My Space password, search index, earlier versions | `/var/lib/local-private` |
| Engineering projects | `/srv/ai-workspace/engineering` |
| Shared datasheets | `/srv/ai-workspace/engineering/Datasheets` (key facts in `/var/lib/local-engineering/datasheets`) |
| Shared KiCad libraries | `/srv/ai-workspace/engineering/Libraries` (the list of added parts in `/var/lib/local-engineering/kicad-parts.json`) |
| Engineering password, settings, Library index | `/var/lib/local-engineering` |
| Scans (photos and sizes, before they go into a project) | `/var/lib/local-engineering/scans` |
| Image models (stable-diffusion.cpp, Z-Image Turbo, SD-Turbo) | `/opt/local-ai/sd` |
| 3D from a picture (TripoSR) | `/opt/local-ai/shapes` |
| Keys for the desktop notifier | `/etc/local-ai-notify` (only you) |
| Program | `/opt/local-ai` |
| Settings, password, search key | `/var/lib/local-ai` |
| Password vault (encrypted), Incognito results | `knowledge/me/.password-vault`, `knowledge/me/.incognito.json`; family: `.incognito-family.json` and `.incognito-<id>.json` in the same folder |
| Keys for the Incognito check helper and the home network check | `/etc/local-ai/check.key`, `/etc/local-ai/lan.key` (root only) |
| Home network and smart home devices | `knowledge/me/.incognito-home.json` |
| Sherlock, Maigret, GHunt, user-scanner, theHarvester, SpiderFoot | `/opt/local-ai/osint`; GHunt's sign-in and Maigret's site list in `/var/lib/local-ai-check` |

The main program cannot see `knowledge` or `invoices`, because it reads web pages.

## What goes online

- Web search and research: search words go to the search services you turn on in Options. Pages are downloaded from their sites.
- News: feeds and chosen articles are downloaded from their sites. Topic and place names go to your search services only where you turn that on.
- Geonews: place names from the news (never your own places or files) go to OpenStreetMap's place search, at most one a
  second, and are remembered so each is asked once. **Check markets** asks Yahoo Finance for prices around the event.
  Map borders are part of the program (Natural Earth, public domain).
- Markets: the symbols you add or search for go to Yahoo Finance. It is free but unofficial, so it may stop working.
  My Space's Markets tab sends only symbols too, through the online check helper: never amounts, platforms or totals.
  Crypto wallets: each wallet's public address goes, alone, to public blockchain services (publicnode.com, mempool.space
  or blockstream.info, Solana's and Aptos's own public servers, TronGrid), and token addresses found on Solana and
  Aptos go to CoinGecko for a price. Never the wallet's name. Those services can see that one computer asked about
  these addresses, and an address shows its own coins to anyone.
  Metals (gold, silver, platinum, palladium, copper) can be added with one click under Edit, or found by name, also in
  Estonian (kuld, hõbe). They show the nearest futures price in US dollars per troy ounce (copper: per pound).
- News pictures: the computer downloads them from the news sites and keeps them for 7 days.
- Weather: the places you choose or search for go to Open-Meteo.
- My Maps: the map is cut from Protomaps' public world map (build.protomaps.com) and road data comes from Geofabrik
  (download.geofabrik.de). Only the country you add is asked for, through the online check helper. Your places, routes
  and areas never leave the computer; road routes are worked out here by Valhalla.
- Chat and Library questions stay on the computer. So does your voice: speech is turned into text here.
- Reading aloud: the answers are spoken on the computer. Only the Kokoro voice model is downloaded once, from GitHub
  (kokoro-onnx releases), and checked before use.
- Speech models are downloaded once from Hugging Face, the first time you use each.
- Offline libraries are downloaded from Kiwix and its mirrors.
- Incognito (only when you run it): see below for what goes where. Passwords never leave the computer.
- Incognito's company check (only when you run it): your company's domain goes to public lists of certificates, web archives, name servers, code sites and
  key servers. A mailbox you choose for "Forgotten accounts" is read in the browser. A few of its mails are kept on this computer (see "Forgotten accounts"); nothing of it goes to the internet.
- Incognito's home part: a smart home device's maker and model go to the NVD (nvd.nist.gov). CISA's list of attacked flaws is downloaded whole, so
  CISA does not learn what you own. "Look from the internet" uses ipify.org and Shodan's InternetDB, which see your internet address. "Find my Wi-Fi on
  the public map" sends your Wi-Fi's BSSID and your WiGLE key to WiGLE. What is found on your
  home network stays on the computer.
- Chosen models are downloaded from Ollama or Hugging Face.
- Engineering: nothing by itself. It talks only to Ollama and My Space on the same computer. When you press "Get the
  datasheet", the datasheet's address (from KiCad's library) goes to the online check helper, which downloads that PDF;
  nothing else is sent. When you press "Get it" with an LCSC number, only that number goes to the helper, which asks
  EasyEDA for the part. Claude Code, if you use it on a project, is online and sends what it reads to Anthropic.
- KiCad (`--kicad`) is installed from the KiCad team's package source on Launchpad (ppa:kicad/kicad-10.0-releases).
- OpenSCAD (`--cad`) is installed from Ubuntu's own packages. It runs offline.
- PlatformIO (`--firmware`) is installed from PyPI, and the chip tools it needs from PlatformIO's registry, while the
  installer runs. Building and uploading are offline after that.
- 3D from a picture (`--shapes`): TripoSR's code from GitHub (VAST-AI-Research) and its model from Hugging Face
  (stabilityai), a small background remover from GitHub (rembg), its own Python 3.12 from GitHub
  (python-build-standalone), and PyTorch and other Python packages from pytorch.org and PyPI, while the installer runs. Making shapes is offline after that.
- The image models (`--images`): stable-diffusion.cpp from its GitHub release, and the Z-Image Turbo and SD-Turbo files
  from Hugging Face (leejet, Comfy-Org, unsloth, Green-Sky), each checked against its published SHA-256, while the installer runs.
  Making pictures is offline after that.
- Home: My Space talks only to the one Home Assistant address you allow with `local-ai-home`, on your home network.

## Add your own library files

Open **Tools → Library** in the top menu. Click **Add files** (or drop files on the page) to add `.pdf`, `.epub`, `.docx`, `.odt`, `.txt`, `.md`
or `.zim` files. Or copy them yourself: documents to `/srv/ai-library/documents`, `.zim` files to `/srv/ai-library`.
They are found within a minute. In the Library tab you can also view, rename and delete your documents. E-books show their cover, and PDF, Word and
LibreOffice files show their own preview picture if they have one.

- **Tags**: give files tags such as *recipe*, *manual* or *guide*. When a question names a tag ("a recipe with eggs"),
  files with that tag are searched first and come first. **Search in** can also be set to one tag.

- **Topics** ties a book to your own files, people and projects (see Topics). **Origin** says whether you got it, wrote it
  or had AI make it.
- Ask with the **Library** tool, or let Auto choose it. Answers name the page or chapter. *Summarise (name)* reads a whole document.
- **Search in** (shown with the Library tool) limits the search, for example to everything except Wikipedia.
- PDF and e-book files packed inside a `.zim` file are read too, up to 3,000 per file.
- Scans without text, and files with a password or copy protection, cannot be read.
- The chat program can read these files, and it goes online. Put private papers in My Space instead.

## Speaking instead of typing

Speech is turned into text on this computer, with Whisper models (faster-whisper). Your voice is never sent online. The
model you choose is downloaded once from Hugging Face, into `/var/lib/local-ai/speech`.

- **Rec** (next to Send): press, say your message, press **Stop**. The text appears in the message box; check it and send.
- **Transcribe** (under **Tools** in the top menu): opens the Transcribe panel on the right, in place of Activity. Press **Transcribe**
  and talk. Your words appear in the live transcript as you speak; the grey part at the end may still change. Press
  **Stop** when done. A window opens on the chat page where you correct the text, name it and pick a My Space folder.
  A small My Space frame in that window does the saving: the chat page gets only the folder names, and the chat program
  never sees the note. If My Space is locked, the window shows an Unlock button. The last transcript stays in the panel,
  with **Save in My Space** and **Copy**, until you start a new one.
- Choose the model and the language under the Transcribe button. Both Rec and Transcribe use them. *Detect* works for
  most speech; choosing the language is more reliable for short messages.
- **Live words** (shown for big models): Whisper works on 30-second windows, so a big model such as Large v3 Turbo or
  the TalTech one takes several seconds for each live update on a processor. So a quick model (*Small*, or the rougher
  but quicker *Base*) writes the grey live words, and the chosen model replaces them with its own text, a few sentences
  at a time, and does the final text. *Off* uses only the chosen model: live words then come every several seconds.
  The models load when you open the Transcribe panel, so they are ready when you start.

| Model | Download | Notes |
|---|---|---|
| Tiny, Base | 75 MB, 145 MB | Fast, rough. Good for trying it out. |
| Small | 485 MB | The default: a good balance on a laptop processor. |
| Medium | 1.5 GB | Better, slower. |
| Large v3 Turbo | 1.6 GB | Very good, needs a strong processor. Best for Estonian if it keeps up. |
| Large v3 | 3 GB | Best, but slow without a graphics card. |
| Distil Large v3 | 1.5 GB | Very good, English only. |

**Other models from Hugging Face.** In **Options → Model for each tool → Transcription**, choose *Hugging Face model…*,
write the model as `owner/name` and press **Save**. Only models with faster-whisper (CTranslate2) files work, at the top
of the model or in a `ct2` folder; only those files are downloaded. For example
`TalTechNLP/whisper-large-v3-turbo-et-verbatim-2604` (Estonian, word for word, about 1.6 GB): with it, also choose
**Estonian** as the language under Transcribe.

Limits: the models run on the processor, not the graphics card (the chat program is kept away from devices for
safety). Browsers allow the microphone only on `localhost`, so Rec and Transcribe work on the computer itself, not from
other home devices. The first use of a model waits for its download.

## Answers read aloud

Click the **speaker** next to Rec to have answers read aloud; click it again to turn it off. It remembers the choice
on each device. Sending a new message, pressing Rec or starting a new chat stops the voice.

- It uses **Kokoro**, which runs on the computer. The first time, it downloads the voice model and the voices once (about
  350 MB for the full model).
- In **Options → Avatar and voice** choose the model (full, medium or small), the voice and the speed. **Try this
  voice** plays a short sample and shows how long the speech took to make. The full model is usually the quickest: the
  small one is only a smaller download, and on many processors it is several times slower.
- **Piper** is the lighter choice for a slow computer: a smaller, quicker model that sounds less natural. Each voice is
  its own download of about 63 MB, made when you choose it: American English (Lessac, Amy, HFC, Ryan, Joe), British
  English (Alba, Cori, Jenny, Alan) and **Estonian** (Mari, Vesta, Albert, Kalev, one download for all four). The voices
  come from [rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices) at a fixed revision and are checked
  before use. Kokoro and Piper each remember their own voice.
- A new chat gets its title after the reading ends, so the two do not slow each other down.
- Voices: American and British English, Spanish, French, Hindi, Italian and Portuguese. Heart and Bella are the best.
  Kokoro cannot speak Estonian: for answers in Estonian choose Piper and an Estonian voice.
- Links, code, pictures and source numbers are left out; tables are read row by row. My Space answers are not read
  aloud, because the chat program cannot see them.

## Avatar

The switch at the top of the home screen changes between the **Dashboard** (clock, weather, markets, news) and the
**Avatar**: a face that listens and answers aloud. It remembers the choice on each device.

- Press **Rec** and talk. Press it again to stop listening. A ring round the face shows how loud you are: amber is too quiet
  to be heard, green is loud enough. When you pause for about 1.5 seconds, Whisper writes down what you said and it goes
  through the same chat as the message box, so tools, Auto and commands work the same. Typing below works too.
- The answer is spoken with the chosen Kokoro voice, and the face moves with the voice. Your words and the answers show
  as speech bubbles. Older ones fade out at the top: scroll up over them to read them again. **Stop talking** cuts the
  voice short.
- **Options → Avatar and voice**, with a live preview that can show each feeling and speak a sample:
  - Look: one of 7 figures, or your own head (8 kinds) and body (7 kinds); spikes; colours turned round the colour wheel
    and leaning towards one colour; head and shoulders or the face only.
  - Behaviour: the mood when nothing happens, the feeling it shows when it hears you, when it answers and when something
    goes wrong; nodding at answers; gathering into a ball while it works; eyes following the mouse.
  - Listening: how long a pause ends what you say, how quiet speech it hears, and whether it starts listening by itself.
  - Waves that spread from the face over the whole background (can be turned off): soft teal while the microphone waits,
    green and carrying your voice outward while it records you, violet and drawing inward while it works on the answer,
    one bright blue ring when the answer comes, and pink-violet carrying its voice while it speaks.
  - Hearing: the Whisper model that writes down your speech. A small one is quick, a big one makes fewer mistakes.
  - Voice: the Kokoro model, voice and speed (the same voice reads answers when the speaker button is on).
  - The settings are kept on the computer, so every device shows the same avatar.
- While it thinks or speaks it does not listen, so it does not hear itself. Ask the next question after it has finished.
- The microphone works only on the computer that runs Local AI (browsers allow it only on localhost). From other devices
  the avatar still answers typed questions aloud.
- The face is [visi](https://github.com/joshkim456/visi) (MIT licence), drawn by the browser with WebGL. It is kept in
  this program (`web/visi.js`), so nothing loads from the internet. My Space answers show only in the Dashboard view.

## Activity panel and Shut down

**Activity** (the arrow on the right edge of the screen) shows the processor, memory and graphics card use, which models are loaded, what the model is
writing now, and a log of each step. Graphics card numbers come from a small helper, `local-ai-gpu`, because Local AI
itself may not see the card. What My Space asks is not shown, only that its model is loaded.

**Shut down** (under the cog button, top right, with Options and Log out) stops the chat, My Space and Ollama. To start again: on Windows, open Local AI from the Start menu. On
Ubuntu, restart the computer, or run `sudo systemctl start ollama local-ai local-private local-ai-check local-ai-gpu local-engineering`.

## Password vault and Incognito

**Settings** has more fields for Incognito: other emails, other phone numbers, usernames and social media links. They are
not put in the CV.

**Password vault** (in Settings) keeps your passwords, one per line, locked with a vault password of its own (at least
10 characters). The file is encrypted (scrypt and AES-GCM). It locks after 15 minutes without use and when you sign out.
After 5 wrong tries it waits a minute. If you forget the vault password, nobody can open it.

**Incognito** (in My Space) checks where your details show up online, with free tools:

| Check | What is sent, and where |
|---|---|
| Passwords in leaks | The first 5 letters of each password's SHA-1 fingerprint, to Have I Been Pwned. Never the password. Needs the vault open. |
| Emails in leaks | Each email, to XposedOrNot (free), or to Have I Been Pwned if you add a paid key. |
| Infected computers | Each email, to Hudson Rock, a security company that collects what password-stealing viruses copied. Shows the computer, the date and the virus, never a password. It may keep the emails; switch it off in the settings if you do not want that. |
| Where your emails show | Gravatar (a fingerprint of the email) and GitHub's commit search. With user-scanner also each email to about 150 sites, which are asked if it has an account. Checks that would message you, or that pose as a browser to get past a site's protection, are left out, and so are adult sites. |
| Accounts with your usernames | Each username, to about 35 sites, plus Sherlock (about 400 sites) and Maigret (500, or all of its over 10,000). 12 big sites that block checks get links to check yourself. |
| Google accounts behind your emails | Each email, to Google, through GHunt. Only after you sign GHunt in (below). Shows what others can see: name, picture, Maps reviews, public calendar. |
| Pages that mention you | Your name (also with your words, and held to the sites you list), other names, emails, phone numbers and usernames, to DuckDuckGo; your names and emails also to Bing News. Your name and other names to Apple's podcast directory. With your own key, the searches with your name also go to Serper or Brave. Each page found is then opened like in a browser; the page is not told what is looked for. |
| Old copies of removed pages | The address of each page you marked **Removed**, to the Internet Archive, to see if it still shows an old copy. |
| Newsletters | Only when you press Unsubscribe: the unsubscribe request, to the address the sender gave in its mail. |
| Data brokers | Nothing is sent. A list of about 30 companies with search and removal links, where you note what you found, and ready letters that you send yourself. |

My Space has no internet, so the online part runs in a small helper, `local-ai-check` (port 8082, this computer only).
It has internet but cannot see any files, and only My Space has its key. Sherlock, Maigret, GHunt, user-scanner, theHarvester
and SpiderFoot are free open-source programs; the installer puts each in its own folder under `/opt/local-ai/osint`, and they run inside the same helper.
Choose which ones to use in Incognito's settings.

### Live view

When a check starts, by hand or by the weekly timer, the box under "Incognito" opens: a radar with an icon for each check, the newest
finding, a log and a bar for each check. Each finding is shown as soon as it is confirmed, for about 2.5 seconds, faster when many wait.
Hold the mouse on it to keep it there. Red is a leak, blue a public trace. Pages known from an earlier check are counted in
the log, not shown one by one again. Passwords are never shown, only where they are used. The live view is kept in memory only
and folds to one line after My Space restarts; the results themselves are saved as before.

### Correct or false, the dossier and the report
Every finding has two buttons: **Correct** and **False**. A username that found many sites can be marked all at once. False hits
stop counting and leave the dossier; click the same button again to undo. The findings are under **Details**, one line per check.

Accounts, Google accounts and pages have a third button, **Removed**, for what was about you and has been taken down. It leaves the numbers, the
map and the to-do list, and stays in the report under **Removed** with the date. If a later check finds it again, it goes back to **Correct** with a
"Found again" mark, a new task and a notice in the bell. A page counts as found again only when it was opened after you marked it, not when a search
engine still lists it. Leaks and leaked passwords do not have the button, because what has leaked cannot be taken back.

Incognito does not show the leaked data itself. The free services tell which kinds of data leaked, not the data, and the stolen files are not downloaded.
To learn which of your passwords leaked, put them in the password vault and run **Passwords in leaks**.

To learn exactly what a company lost about you, press **Ask what leaked** next to the leak, on the map or in the report. The letter names the breach, asks for
a copy of your data (Article 15 of the GDPR) and asks which of it leaked and how passwords were protected. Only your name and the emails that were in that
leak are ticked. Find the company's privacy address on its website, write it in, send the letter from your own mail program and press **I sent it**.
The deadline is counted under **Letters to other websites**. Leaks that are lists from many places have no button, because there is no company to ask.

- **Dossier > Map** draws the person, their details, and the accounts, leaks and pages each one led to. Filled circles are marked correct,
  dashed ones are not looked at yet. Blue dashed lines are connections Incognito worked out itself: the same company in a leak and an
  account, a profile that names another of your details or links to another account, an email and a username with the same name.
  An account found by a username and one found by an email on the same website are tied too. It says **same account** when a mail of the website names
  the username, and **maybe** when only the website is the same.
  Click a circle for more, drag to move, hide kinds with the buttons above.
- **New details to look at** lists emails and usernames that are tied to your accounts but are not in the settings, such as an old address. They come from
  the mails under **Forgotten accounts** (whom a mail was sent to, or what it says) and from public profiles that Maigret read. Each says where it was found and with which
  of your details. **Correct** draws it on the map with its accounts and puts it in the report, **False** leaves it out. Both can be changed later under **Details you looked at**.
- **Dossier > Platforms** sorts the websites with your accounts by type, such as games, shops or social media. Open a type to see each website, which username or email
  led to it, and its **Correct**, **False** and **Removed** buttons. False and removed accounts are left out, and **Only correct** hides those not looked at yet. The same numbers are
  in the chart **Where your accounts are** among the statistics, with **Social media** next to it in a column of its own that names each platform, and the report's PDF lists the confirmed ones. About 300 known websites are sorted by a built-in list, others by the
  labels Maigret gives them (from the next check of usernames on); the rest are under **Other**. A leak alone does not count as an account.
- **Dossier > Report** uses only what you marked correct. It lists what to do, the most urgent first, with a box to tick, and what others
  can find out. **Save as PDF (A4)** or **Open to print** gives the whole report on paper, with boxes to tick by hand.
- Each person has their own. It is all worked out on this computer; nothing goes online.

### More details for the search
Incognito's **Settings > My details** (or the name of the family member you have chosen) holds more fields. All are optional.

| Field | What it is used for | Sent online |
|---|---|---|
| Date of birth, national ID number, MAC addresses | Looked for on every page that is opened, so you see which page gives them away | No |
| Domains | Searched for on other websites | Yes, to the search engines |
| Car number plates | Searched for with and without the space, for example in old sale ads | Yes, to the search engines |
| Place of birth | A word about the person | Yes, with the name |
| Nationality, photo | Shown in the report and the dossier | No |

They are kept in the same private file as the results, which is not encrypted like the password vault. Leave out what you do not want there.
Pages that were read before are read again once after you change these.

The owner of a car cannot be looked up by its number: Estonia's Transport Administration gives that only to those with a justified interest. Under the field is a
link to its official vehicle check, which you use yourself.

### Letters to data brokers
Set a company to **My data is there** and press **Letter**, or **Write to all** to go through them one by one. Nothing is sent by Incognito: **Open in my
mail program** fills in a new email there, and you press Send. Without a mail program, copy the address, subject and text into your webmail.

1. Write what you found and where, such as the address of the page about you. Some companies, Inforegister among them, may not act on a general "delete everything".
2. Look under **Details of you in the letter**. Your name and emails are in it; phone numbers, usernames and address only if you tick them.
3. After sending, press **I sent it**. The month that the GDPR gives them starts then.

| When | What Incognito does |
|---|---|
| The month is over | Tells you in the bell and in the report, with a reminder letter ready |
| 14 days after the reminder | Offers a complaint to Estonia's Data Protection Inspectorate, in Estonian. Send it with their form, signed digitally, with your letters attached |
| They write that they need more time | Tick that in the letter window: the deadline becomes three months, the most the GDPR allows |

- Letters are in Estonian for Estonian companies and in English for the others. You can change the language and the text.
- The addresses were read from the companies' own privacy pages on 23/12/2026. Where none was found, use the company's form, or write in the address
  yourself and it is remembered.
- American people-search sites may say that the GDPR does not bind them. Their own removal form (**Removal**) is usually quicker. Public registers and
  credit companies may keep what the law lets them keep, but must tell you why.
- Read the letters before you send them. They are not legal advice.

### Letters to other websites
**Write a letter** does the same for any website or company. Pages in the report, leaks, forgotten accounts and old copies have their own button, which fills in
the address. Press **I sent it** after sending: the letter is listed here with its deadline, and the reminder and the complaint come as above. **They did it**
closes it, and so does marking the page or account **Removed**.

### Remove from search results
When a website will not delete a page, you can ask Google and Bing to stop showing it for searches of your name (Article 17 of the GDPR). The page itself stays
online. Both take requests only through their own form, so Incognito writes the text and you send it.

1. Press **Submit links** and paste any links, one on each line. The **?** shows the format: the page's whole address, beginning with `https://` or `http://`.
   Addresses of search results do not count. Pages you marked **Correct** can be added with a button, and have their own **Remove from search**.
2. Check the name, tick the reasons that are true, and add your own words. A good explanation matters: they weigh it against the public's interest.
3. **Open the form**, copy the parts into it and send it. Then press **I sent it**. The month they have to answer is counted from then.
4. Press **It is hidden** or **They refused**. After a refusal, or when the month is over, a complaint to the Data Protection Inspectorate is ready.

- Google's form asks for your email. Bing's also asks for a document that shows who you are, and wants each link in a field of its own.
- DuckDuckGo takes most of its links from Bing, so a removal there should help in both.
- At most 30 links go in one request. Bing wants all links in one request to have the same reason.
- If the page is deleted already but still in the results, use the quicker tools linked at the bottom of the panel.

### Old copies of removed pages
A page that was taken down may still be in the Internet Archive. The check looks for each page you marked **Removed**, and **Letter to the Archive** asks to
exclude the copies. The Archive looks at each request and promises nothing beforehand, so no complaint is offered after the reminder.

### Forgotten accounts
Your old mail knows where you once signed up. Incognito reads a copy of your mailbox and lists the websites that welcomed you, asked you to confirm your email, or
wrote about a password or a sign-in. The longest silent ones come first.

1. Gmail: open [takeout.google.com](https://takeout.google.com/), press **Deselect all**, tick only **Mail**, and create the export. The link can take hours.
   Other mail: add the account to Thunderbird, which keeps each folder as a mailbox file.
2. Unpack the `.zip`. The file ends with `.mbox`.
3. In Incognito press **Choose mailbox files**. Large mailboxes are fine; keep the page open until it says **Finished**. If you have several mail accounts, choose
   all files at once with Ctrl, or press **Add more mailboxes** later, here or under **Newsletters**. The lists are joined, your marks and tags stay, and
   **mailboxes read so far** shows which ones are in. Single mails (`.eml`) work too; many of them can be chosen together.
4. Press **Read mails** next to a website to see what it wrote: the sender's full address, the subject and the text.
5. Mark what is still yours as **Correct**, and use **Deletion letter**, or delete the account on the site itself.
6. Under **Usernames found in these mails**, mark your own as **Correct**. Only those go to the dossier and the report, connected to their websites.
7. Delete the export. It holds all your mail.

- The file is read in the browser. Saved are the senders' names, dates and numbers, and up to 4 mails for each account: the welcome and the confirmation first, then
  password and sign-in mails. Pictures and attachments are not kept, and long mails are cut at 4000 characters.
- The saved mails are in a hidden file in **About me**, not encrypted. Passwords that are recognised are hidden, and the secret parts of links are cut before saving.
  **Clear this list** deletes them.
- Usernames are guessed from words such as "Username:", greetings and profile links, so some are wrong. To look for one on other websites, add it to your usernames in Settings.
- A list made by an older version has no mails or no email addresses in it. Read the mailbox again to get them; your marks stay.
- Spam and your own sent mail are skipped in a Gmail export. A false mail can still look real, so open the website yourself, not from the mail.
- Words are recognised in English, Estonian, Russian and Finnish, with a few in German, Swedish and French. Other senders are listed separately.

### Newsletters
When the mailbox file is read under **Forgotten accounts**, Incognito also lists every sender that lets you unsubscribe, below it under **Newsletters**. A list read before this
was added has none, so read the mailbox once more.

1. Tag each sender **Keep** or **Unwanted**. With the search box you can tag all senders that fit at once. After several mailboxes, the list next to it shows one of your
   addresses at a time.
2. Press **Unsubscribe from all unwanted**, or the button next to one sender.
3. Go through what is left under **Unwanted**: open the page or send the mail, then press **I did it**.

| Way | What happens |
|---|---|
| Automatic | The sender takes the standard one-click request (RFC 8058), as the button in Gmail does. My Space asks the online helper to send it, only when you press the button |
| On their page | The sender only has a link. You open it and confirm there |
| By mail | The sender wants a mail. It opens ready in your mail program, and you send it, from the address that gets the newsletter |

- The statistics show the total, and how many are **Keep**, **Unwanted** (still to leave), not decided and unsubscribed.
- "Accepted" means the sender's server took the request, not that the mails have stopped. They get 10 days. If you later read a newer mailbox file and they still wrote after that,
  they are back under **Unwanted**.
- Do not unsubscribe from senders you never dealt with: it tells them that somebody reads your address. Mark them as spam. Mails in Gmail's Spam and Trash are skipped, and nothing is sent
  automatically if your mail server marked the newest mail as not proven to be from its sender (DKIM).
- One sender address counts as one subscription, for each of your addresses. If a company sends several newsletters from one address, the link of the newest mail is used.
- Links in the text are recognised by words in English, Estonian, Russian, Finnish, German, Swedish and French. Up to 8 mails of a sender without a standard link are looked through.
- The links hold a code that belongs to you. They are in a hidden file in **About me**, not encrypted, and are only sent to the sender's own address. **Clear this list** deletes them.

### My companies online
Takes the domains from the companies in **Settings** (website or email; Gmail and the like are left out) and shows what strangers can find: forgotten or internal
addresses, public work emails, domains that look almost the same, and public code that names you. Your own website is not opened or tested. The first time you
confirm that the domain is yours. It can take 20 minutes for each. Press **It is fine** for what is meant to be public; the next check marks what is new.

It uses two programs that the installer adds, and works with either one:

| Program | Note |
|---|---|
| theHarvester 4.11.1 | Needs Python 3.12 or newer, which the laptop has. Only its public lists are used |
| SpiderFoot | Its last change was in November 2023. It needs old parts, so it gets a Python 3.11 of its own and runs only inside the helper, which sees no files |

### Home network and devices
In Incognito, below Data brokers, when your own results are shown. It belongs to the whole home, and its tasks are in your own report.

**Network > Check my home network** asks first if the network you are on is yours, and remembers the router. It takes about a minute and shows:

| What | How |
|---|---|
| Devices, their makers and names | Asks each address on the network, and reads the names devices give out themselves |
| Open doors (ports) | Tries about 50 common ones on each device. Risky ones, such as Telnet or an open database, become tasks |
| Router | If it opens doors when programs ask (UPnP), and which ones are open that way |
| Wi-Fi | Open, old (WEP, WPA1) or good protection, and another open Wi-Fi with your Wi-Fi's name |

- It never signs in, never tries a password and changes nothing. On any other network than the one you confirmed, it does nothing.
- Press **I know it** next to your own devices. A device that you do not know stays marked. Phones often hide their real address, so they may show up as new.
- Devices that sleep can be missing, and so are devices on a guest Wi-Fi. Doors opened by hand in the router are not seen; look at them in the router.
- **Look from the internet** asks ipify.org for your internet address and Shodan what it already knows about it. Only when you press it.
- **Find my Wi-Fi on the public map** asks WiGLE, a map made by volunteers, if and where your Wi-Fi was recorded, and when last. Only when you press it. If it is
  there, **Ask WiGLE to delete it** opens a ready email that you send.

To use WiGLE: make a free account at [wigle.net](https://wigle.net), open [wigle.net/account](https://wigle.net/account), and copy the text called "Encoded for use" into
the window. The BSSID is your Wi-Fi's hardware address; the network check fills in the one this computer uses. Your router has another for each band. The key is
kept in your private folder, not encrypted like the password vault, and is not shown again. New accounts can make only a few searches a day.

**Smart home** is a list of your devices: maker, model, firmware version, MAC address, Bluetooth name and identifier. **Check all for known flaws** looks up
each maker and model in the NVD, the public list of known flaws, and marks those that CISA lists as used in real attacks. Write the model as short as
the label does (`Tapo C200`, not `Tapo C200 v3 EU`). "None listed" is no proof: a flaw that nobody has reported is in no list. The Bluetooth fields only
help you recognise a device. The NVD answers slowly, so allow about 10 seconds per device.

**Check every week and tell me** repeats both once a week while the computer is on, and puts new devices and new flaws in the bell. Away from home it leaves the network alone.

The network check is a program of its own, `local-ai-lan` (port 8085, this computer only). It reaches the home network but not the internet, and has no
access to your files. The flaw lists are read by the online helper, which gets only the maker and the model.

### Checking for your family
Incognito's **Settings > Family** holds the details of people you check for, up to 12: full name, emails, phone numbers, usernames, words about them,
social media links and an address for the letters. They do not need an account. Ask them first; the form has a box for that.

- With someone in the list, buttons at the top choose whose results you see: **Me** or a name. **Check everything**, the settings for finding pages,
  data brokers, letters and **Search in your own browser** then work for that person.
- **Check several** checks the people you tick, one after another. The weekly check takes everyone.
- Each person's results are in their own file. **Remove** deletes their details and results.
- Passwords are only checked for you, because the vault is yours. Keys, the choice of programs and the weekly check are shared.
- Anyone who can open your My Space sees everybody's results. Their details go online in the same way as yours (see "What goes online").

### Pages that mention you

A news article may name you once, far down in the text, so one plain search does not show it. Incognito therefore makes several
narrow searches, opens each page found (up to 150 in one check) and looks for the name in it. You see each page once, with the passage that names you.

| In Incognito's Settings | What it does |
|---|---|
| Words about you | Employer, school, town, a show or project. The biggest help: they find more pages and tell you from others with your name. The first 6 are searched for. |
| Sites to look in | Each is searched on its own for your name. At first Postimees, Delfi, ERR and Õhtuleht. |
| Other names | First and last name together: a former name, another spelling, your name in Cyrillic. |
| Country for the search | Which country's results come first. |
| Search with your own key too | Optional: Serper (Google's results) or Brave. The key stays in My Space and goes only to that service. |
| Podcasts | Episodes that name you, from Apple's free directory. |
| Use my work, projects and schools | Employers, projects and schools from the CV part of Settings also count as words about you. On at first; they are sent with your name. |

- It needs your **full name**: from Settings, or from your own card in Contacts (the one with your email or phone number). With only a first name it asks for the rest and does not search for the name, because that finds strangers.
- **News** comes first, from Bing News' public feed, which searches inside the articles. It has no human check, so a check finds something even when DuckDuckGo refuses.
- **Search in your own browser**: DuckDuckGo refuses programs often, and Google does not allow them at all. So you do the search: click Google, Bing or
  DuckDuckGo next to a search, and bring the results back. Either press Ctrl+A and Ctrl+C on the results page and paste it into Incognito, or drag
  **Send to Incognito** to the bookmarks bar once and click it on each results page. Only the links and the words beside them are taken. Each page is
  then opened and checked. If you open My Space at another address (`localhost`, an IP number), drag the bookmark again from there.
- **Correct** also adds that site to the next searches. **False** hides a page of somebody with your name and stops counting it.
- **Add a page**: paste the address of a page that is missing. It is read and kept with the others.
- A name counts in small or big letters, without accents, with a middle name, as "Last, First" and with common endings ("Tamme", "Tammega").
- A page that named you before stays in the list when a search does not show it. Pages are read again after 30 days.
- Searches go slowly on purpose, about 8 seconds each. If DuckDuckGo asks for a human check, Incognito waits, tries that search once more, then stops and says how far it got. The next check starts with the searches that were left.
- It cannot find everything: pages no search engine has, posts behind a sign-in (Facebook, Instagram), and names only in a picture or a video.

### GHunt sign-in

GHunt needs a Google account to ask Google. Use a spare Google account, not your main one: GHunt keeps a key to that
account in `/var/lib/local-ai-check`, and Google may limit accounts that are used this way. You do this once; it also covers your family.

1. On the laptop, install the **GHunt Companion** extension: [Firefox](https://addons.mozilla.org/en-US/firefox/addon/ghunt-companion/) or
   [Chrome](https://chrome.google.com/webstore/detail/ghunt-companion/dpdcofblfbmmnikcbmmiakkclocadjab). Best in a separate browser profile
   where only the spare account is used.
2. In a terminal, run this. If it asks for a password first, that is your Ubuntu password.

   ```
   sudo -u aicheck env HOME=/var/lib/local-ai-check /opt/local-ai/osint/ghunt/bin/ghunt login
   ```

3. Type `1` (listening mode) and press Enter. In the extension, choose the matching option and sign in with the spare account.
4. It worked when the terminal shows the account's name and email, then "Cookies and osids generated !".
5. In Incognito, choose **Check one part > Google accounts behind your emails**.

The terminal shows secret keys while you sign in, so do not share a picture or copy of that window.

| Problem | What to do |
|---|---|
| Option 1 keeps waiting | Ctrl+C, run it again and type `2`: copy the text from the extension and paste it into the terminal |
| "The oauth_token may be expired" | Start again and finish the steps quickly |
| "No such file" or "command not found" | GHunt is not installed. Run the installer again and look for a note about GHunt |
| Incognito says the sign-in has run out | Run the same command again |

To sign out and delete the saved key:

```
sudo -u aicheck env HOME=/var/lib/local-ai-check /opt/local-ai/osint/ghunt/bin/ghunt login --clean
```

Without the sign-in, the Google check just says it is not signed in; everything else works.

Limits: there is no free way to find which sites have your phone number, so phone numbers are only searched on the web.
Usernames found on a site may belong to someone else. DuckDuckGo may ask for a human check; Incognito then waits once, stops and does not
try to get around it. Maigret's Cloudflare bypass is never used either. Sign-in and password-reset pages are never used to
test for accounts. Sherlock and Maigret find many sites, so expect some wrong hits: open each one before you act on it.

## Problems

- Restart: `sudo systemctl restart local-ai`
- Shut down does nothing: run the installer again; it sets up `local-ai-stop.path`, which does the stopping
- See errors: `journalctl -u local-ai -n 50`
- Forgot the password: `sudo rm /var/lib/local-ai/auth.json`, then run the installer again. For My Space: `/var/lib/local-private/auth.json`
- My Space cannot open a file: run the installer again to fix its permissions
- My Space errors: `journalctl -u local-private -n 50`

## Tests

`pip install -r requirements.txt pytest`, then `python -m pytest tests`
