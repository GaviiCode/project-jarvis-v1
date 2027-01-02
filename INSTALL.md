Project JARVIS - Installation Guide

Quick install

You need one file: `Install-JARVIS.bat`.

1. Put it in the folder where JARVIS should live, for example `D:\Apps`. Avoid
   folders that sync with OneDrive.
2. Double-click it. A window opens and makes a `JARVIS` folder next to the file. Sign in to
   GitHub if the browser asks.
3. Choose Quick, or Custom for extras: offline AI, Nmap, Blood Browser and Hermes.
4. Paste the API keys you want. Each is tested before it is saved, and Skip leaves one out.
   April needs a Groq key or offline AI to answer. Everything else is optional.
5. Wait while it installs, then choose Start JARVIS.

Run the same file again to update or repair that folder.

JARVIS Setup

`JARVIS Setup` on the desktop opens the same window later:

- Change API keys: add, replace or remove keys.
- Check for problems: tests the internet, free space, packages, voice models, microphone,
  ports and each saved key, and says how to fix what it finds.
- Repair: puts back anything missing or broken. Keys and settings stay. Close JARVIS first.
- Add extras: offline AI, Nmap, Blood Browser or Hermes.

If an installation stops, the window explains why. Try again continues with the finished
parts. Copy report copies details for whoever helps you, without your keys or Windows user
name. Logs are in `.install-temp\logs`.

If the window can't open, setup continues in a text console. To choose that yourself, run
`setup.bat --text`.

Inviting someone

This is only needed for a private repository. Invite their GitHub account under
Settings > Collaborators, for `project-jarvis-v1`, `holo-listener-aid` or both. They
must accept each invitation before installing.

If Windows shows a warning

Windows may warn about any file downloaded from the internet that is not signed by
a registered publisher. The installer is plain text, so you can open it in Notepad
to check it first. Only run a copy that came from you or this repository. Copying
it by USB drive usually avoids the warning.

Requirements

64-bit Windows 10/11 (Intel or AMD), an internet connection and at least 13 GB of
free space.

Nothing needs to be installed first. Setup downloads what is missing:

- Python 3.12, Node.js and Git: private copies in `.runtime`. Other versions
  already on the PC are left alone.
- Microsoft Visual C++ runtime: Windows asks for permission to install it.
- Ollama and its offline model: optional, about 7 GB. Setup asks first.

Do not distribute .venv or your real .env.

Folder layout

The setup script automatically downloads the GUI source into the project’s
`.dependencies` directory. No sibling folder or manually placed GUI is required.
If a `holo-listener-aid` folder already exists beside the backend, setup uses it
and does not move or delete it.

Running setup again also updates the GUI in `.dependencies`, unless you have edited
it. If the GUI cannot be installed, setup finishes without it and says why. JARVIS
still works by voice, but typed chat and the panels need the GUI.

If a repository is private, the GitHub account signed in to Git on the new PC needs
access to it. Setup opens a GitHub sign-in when needed.

To use a different GUI repository, set `JARVIS_GUI_REPOSITORY` before running
setup. The default is the official `GaviiCode/holo-listener-aid` repository.

Installing from an existing project folder

Double-click `setup.bat` in project-jarvis-main and follow the window. It is safe
to run again if something fails.

The setup script creates .venv, downloads the GUI dependency when needed, installs requirements.txt, installs the optional Hermes Agent, if you chose it, and its Spotify plugin into `.hermes-agent` with project-local data in `.hermes` (setup continues with a warning if this fails), validates the config, prepares .env, checks TTS/Ollama, installs GUI dependencies, builds the GUI, and tests the backend import.

API keys

Open JARVIS Setup and choose Change API keys. The keys are kept in `.env`, which you can also
edit yourself. Groq, Gemini and Cloudflare keys work straight away; restart JARVIS after
changing the others.

Web search and webpage reading need no key.

Groq keys

`.env.example` is the template for `.env` and explains every setting.

Everyday keys are `GROQ_API_KEY`, `GROQ_API_KEY_2`, `GROQ_API_KEY_3` and so on, as
many as you like. When one runs out, April moves to the next and stays there. When
all have run out she answers with Ollama on this PC until Groq accepts one again.
Groq counts usage per account, so keys from the same account run out together.

Special keys are `GROQ_SPECIAL_KEY`, `GROQ_SPECIAL_KEY_2` and so on. April uses them
with Groq's best model for hard questions, coding and writing. When they run out, the
everyday keys and model take over. To turn an everyday key into a special one, rename
its line. Change the model or tasks in `data/config.json`:

`"special_model": "openai/gpt-oss-120b", "special_tasks": ["hard", "coding", "writing"]`

`Switch to the second key`, `Use the next key` or `Use special key 2`

`Which key are you using?` or `Show my keys`

`Use your best model: should I learn Rust or Go?`

You can also type `add groq key` or `add special groq key` followed by the key in the
chat. It is saved on this PC in `data/groq_keys.json` and isn't sent to the AI. Don't
say keys out loud.

Websites

JARVIS opens sites in your own Chrome, where you are already signed in. To let it
also click, type and scroll there, do this once:

1. In the Chrome profile you want JARVIS to use, install the Playwright Extension:
   https://chromewebstore.google.com/detail/playwright-extension/mmlmfjhmonkocbjadbfplnigmagldckm
2. Open the extension and copy its token into `.env` as `JARVIS_BROWSER_TOKEN`.
   Treat it like a password: programs that have it can control that profile.
3. Open `chrome://version` in that profile. Put the last part of "Profile Path",
   for example `Profile 1`, in `.env` as `JARVIS_CHROME_PROFILE`.

JARVIS controls only the tabs it opens, in a tab group named JARVIS, and any you
share with it. It asks before clicking things like buy, send or delete, and never
types into password or card boxes.

`Open the careers page on Stripe`

`Now open the pricing page`

`Open YouTube and search for lofi`

`Click sign in`, `Scroll down`, `Go back` or `Close the browser`

Reading and summarizing pages

JARVIS can read a page without opening it on screen. A summary sends the page's text to
your AI provider.

`Summarize https://example.com/article`

`What does example.com say?`

`Read example.com`

Some pages are almost empty until their scripts run. Setup can install Blood Browser
(https://github.com/context-dot-dev/blood-browser, about 40 MB) for those. It is only used
when the normal reader finds little or no text, and never for clicking, typing or YouTube.

Its Windows version is experimental, and it has had no security audit; its makers advise
opening only pages you trust. JARVIS runs it without your API keys, sign-ins or access to
your local network, but that isn't full protection. To stop using it, set
`JARVIS_BLOOD_BROWSER=off` in `.env`. To add it later, run setup again.

YouTube

Say `Open YouTube` first. While that tab is open, these go to YouTube instead of Spotify
or the AI:

- Search: "search mrbeast", "search lofi and play the first video".
- Click what's on the page: "click this video Squid Game", "click the second video".
- Play, searching if it isn't on the page: "play Squid Game by MrBeast", "play the latest
  video by MKBHD".
- Control: "pause", "play", "full screen", "exit full screen", "volume up", "volume 50",
  "mute", "next video", "previous video", "skip the ad", "skip forward 30 seconds",
  "go to 2:30", "restart the video", "speed 1.5", "captions on".

"Play some music", "play the song Hello" and anything "on Spotify" still go to Spotify.
"Play Squid Game by MrBeast on YouTube" works without opening YouTube first. JARVIS
can't see YouTube tabs you opened yourself unless you share them with it.

Seeing and controlling the PC

This is off until you say or type "enable PC control". It needs `GEMINI_API_KEY`.

- See: "what's on my screen", "read this error".
- One action: "click Save", "double click Report", "type hello", "press ctrl s", "copy this".
- Cursor: "move the mouse to Save", "move the cursor to the top right", then "click".
- Scroll: "scroll down a lot", "scroll left", "scroll to the bottom".
- Windows: "switch to Chrome", "minimize this window", "close Notepad".
- A task: "on my PC, open Notepad and write a shopping list".
- Control mode: say "take control", and anything that isn't another JARVIS command or
  ordinary conversation becomes a PC task, such as "fill in this form". It ends when you
  say "release control", or after five minutes without a PC command.
- If a task stops halfway, say "continue" within five minutes.
- Stop: say "stop", press Ctrl+Alt+Q, or move the mouse.

JARVIS asks before sending, deleting, installing and similar steps, before opening
programs by double-click, and before closing a window you didn't ask to close. It
won't enter passwords or card details, complete payments, or type into terminals.

During a task, pictures of the screen go to Google Gemini. On the free plan Google
may use them to improve its products. Password managers and banking windows are
blacked out by their titles, so close anything else private first. To hide more
windows, add words from their titles to `data/config.json`:
`"control": {"private_windows": ["payroll"]}`. The models can be changed there too:
`"vision": {"models": ["gemini-3.8-flash", "gemini-3.5-flash-lite"]}`.

Apps running as administrator can't be controlled. `data/pc_control.log` lists what
was done, without pictures or typed text.

Pictures, music, video and documents

Attach files with the + button, drop them on the window, or paste a picture. Then type or
say a question about them. This needs `GEMINI_API_KEY`.

- Pictures: PNG, JPEG, WebP, GIF, BMP, TIFF, HEIC.
- Sound: MP3, WAV, M4A, FLAC, OGG, WMA and more. April hears the music itself, not only words.
- Video: MP4, MOV, MKV, WebM, AVI and more. April sees up to 24 pictures from it, and its sound.
- Documents: PDF (also scanned), Word, Excel, PowerPoint, OpenDocument, EPUB, RTF, email, web
  pages, and any text or code file. For `.doc`, `.xls` and `.ppt`, save as the newer format first.

`What's in this picture?`, `Summarize this document`, `What instruments are in this song?`

`Open the file I uploaded`, `Play this song`, `Open the document and read me its first question`

Opening shows a copy, so save it somewhere else if you change it. Scripts are only shown in
Notepad, never run.

By voice, say what you mean, such as "this picture" or "the document". Files stay attached for
more questions until you remove them, close JARVIS, or leave them alone for two hours. To remove
them, use the x or say "remove this file", "remove the picture" or "remove all files". Your own
file on the PC is never deleted.

Attached files are sent to Google Gemini when you ask about them. On the free plan Google may use
them to improve its products, so don't attach anything you wouldn't share. If Gemini is unavailable,
the text of documents and the words of recordings go to your usual AI instead (recordings are
turned into text by Groq). If you picked Ollama yourself, documents that hold only text stay on this
PC. The models can be changed in `data/config.json`:
`"files": {"models": ["gemini-3.8-flash", "gemini-3.5-flash-lite"]}`.

Making documents, pictures, sound and video

Ask for a file and April makes it, opens it, and saves it in the `JARVIS` folder in Documents.
Nothing there is ever overwritten.

- Documents: Word, PDF, Markdown, text, and web pages. `Make a PDF about healthy breakfasts`
- Presentations: PowerPoint, with charts, tables and speaker notes. Add "with pictures" for drawings.
- Spreadsheets: Excel with formulas and charts, or CSV. `Make a spreadsheet for my monthly budget`
- Pictures: drawings, logos, posters, diagrams (PNG, JPG, WebP, SVG). `Draw a fox in the snow`
- Charts: `Make a bar chart of the five longest rivers`
- Animations: GIF, MP4 or WebM. `Make an animated GIF of a bouncing ball`
- Speech: stories, podcasts with two voices, voice-overs. `Make a podcast about ancient Rome`
- Music: instrumental pieces. `Compose a calm piano melody`. Sound is MP3, WAV, FLAC or OGG.
- Video: narrated scenes with music and captions, up to 3 minutes. `Make a 30 second video about rainbows`

`Save that as a PDF` keeps April's last answer, `Turn this document into a presentation` uses an attached
file, and `Convert this picture to JPG` converts one. `Open the video you made`, `Open my creations`

All of this is free. Words go to Google Gemini, or to your usual AI if Gemini is unavailable, and speech
is made by Google's voices, or by April's own English voice. If you picked Ollama yourself, everything
stays on this PC. Chrome or Edge is needed for drawings, charts, PDFs and videos. Check facts and numbers
before you rely on them.

For photo-like pictures, add a free Cloudflare token. At
https://dash.cloudflare.com/?to=/:account/ai/workers-ai choose "Use REST API", create a token, and put the
account ID and the token in `.env` as `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN`. It is then used for
pictures, also in presentations and videos, and can change a photo you attach: `Turn this photo into a
cartoon`. The description, and a photo you want changed, go to Cloudflare. The free amount is about 95
pictures a day. On Cloudflare's paid plan, more than that costs money. Without a token, or when the free
amount is used up, April draws an illustration instead. Diagrams, SVG and transparent pictures are always drawn.

Songs with singing and filmed clips need Google's paid models, which then also make the pictures. They are off until you say `Turn on paid media`, and need billing on your Gemini key. In January 2027 Google
charged about 3 to 7 US cents for a picture, 10 cents for a song, and 7 cents per second of a clip.
Every picture in a presentation or video counts. `Turn off paid media` stops it.

How April hears you

While April is awake, each thing she hears is sent to Groq to be turned into text.
That includes other people talking nearby and security commands. While she sleeps,
and while she listens for interruptions, the sound stays on this PC. If Groq is
unavailable, a smaller model on this PC takes over.

Settings are in `data/config.json`:

`"speech": {"engine": "groq", "vocabulary": ["Diljit Dosanjh", "Chandigarh"]}`

- `engine`: `"local"` never sends recordings to Groq, but makes more mistakes.
- `vocabulary`: names, artists and places April should recognize.

If she still mishears you, check the microphone level in Windows under
Settings > System > Sound > Input.

Interrupting April

Talk over April and she stops. It takes real words, said at a normal voice towards
the microphone. She ignores noise, "hmm", quiet talk and her own voice. A short
command such as "stop", "wait" or "April" also works when said a bit quieter, and is
the only thing that cancels an answer she is still working on.

To set the loudness for your microphone and room, close April and run:

`.venv\Scripts\python.exe scripts\test_interruption.py --save`

It is stored in `data/config.json` as `"interruption": {"threshold": 0.015}`. Raise it
if quiet talk stops her, lower it if you have to raise your voice. Add
`"any_word": false` to go back to stopping only on commands.

Spotify credentials

Hermes connections

Address a request to Hermes from JARVIS, for example:

`Hermes, play my Discover Weekly on Spotify`

`Hermes, show my calendar for tomorrow and summarize unread Gmail`

The first use may open Hermes setup/OAuth flows. Spotify requires your own Spotify developer app and login; Google Workspace requires Google OAuth approval.

Calls from your phone

You can talk to JARVIS from your phone's browser, as in a phone call. There is no phone number.

1. Install Tailscale (free for personal use, https://tailscale.com/download) on this PC and on the phone, and sign in with the same account on both.
2. Run `phone_call.bat` and choose a PIN. If Tailscale shows a link, open it once to allow HTTPS.
3. Start JARVIS. On the phone, open the address that `phone_call.bat` showed, enter the PIN and tap Call.

Say "goodbye" or tap Hang up to end the call. Keep the page open and the screen on during a call. Talk over JARVIS to stop an answer.

On a call you can chat, hear your email, calendar and reminders, add events and reminders, and ask for the weather or a web search. Controlling the PC, sending email, and changing or deleting things are refused. Only devices in your Tailscale account can reach the page. Five wrong PINs block calls for 15 minutes. `phone_call.bat off` turns calls off.

Telegram: chat, voice notes and calls

You can chat with April, send her voice notes and call her in Telegram, from any phone or computer where you use it. Nothing else is needed on the phone.

Telegram can't call your own account, and its bots can't take calls. So April gets a Telegram account of her own, which needs a second phone number.

1. Make April's account in the Telegram app, with the second number.
2. Signed in as that account, open https://my.telegram.org, choose API development tools and create an app. Any name will do. Note the API ID and the API hash.
3. Run `telegram.bat`, enter both, and sign in with April's number.
4. It shows a code. Send that code to April from your own Telegram account. From then on she answers only you.
5. Start JARVIS. Write to April, hold the microphone button for a voice note, or tap the phone icon to call her.

Everything that works by voice at the PC works here too, also controlling the PC. Say or write `enable PC control` once to switch that on. April still asks before anything risky: answer `yes` or `no` within a minute. Write `stop`, or talk over her on a call, to stop what she is doing. Say "goodbye" to end a call.

- JARVIS must be running on this PC. Messages sent while it was off are not carried out.
- Forwarded messages are never carried out, because someone else wrote them. Attach files in the JARVIS app instead.
- Whoever can use your Telegram can control this PC. Turn on two-step verification and a passcode in Telegram.
- Chats and voice notes pass through Telegram's servers and stay in the chat until you delete them. So do replies about your email, calendar or screen.
- Telegram watches accounts used through apps like this one and may ban them, and its rules limit using its data with AI. Don't use an account you can't lose.
- `telegram.bat off` signs April out. Her sign-in is kept in `%APPDATA%\JARVIS\telegram.json`. Never share that file.

Gmail accounts

JARVIS supports multiple Gmail profiles. The first account keeps using the
existing `~/.gmail-mcp/` credentials when present. For additional accounts,
say `switch my Gmail account to work`. JARVIS creates a separate profile under
the operating system's application-data directory and reconnects Gmail using
that profile. Complete the Gmail OAuth flow for the selected profile before
requesting mail from it. You can say `show my Gmail accounts` to see the
configured profile names and the active account.

Examples:

`Read my emails and tell me what I need to know`

`Show my unread emails`

`Switch my Gmail account to personal`

Security checks

JARVIS can look for weaknesses on this PC, your home network, practice labs, your
websites and client systems you have written permission to test. It finds and
explains problems. It never attacks, guesses passwords or exploits anything.

Add targets in the GUI's Security panel. Each gets a permanent number to use by
voice. Targets can't be added by voice.

`Check my PC`

`Show my targets`

`Scan my network`

`Scan target 2`

`Scan status` or `Stop the scan`

`Explain finding 3`

`Make a report for target 2`

Only scan what you own or have permission to test. Client systems also need a
permission reference and dates, and JARVIS asks before each scan. Your home network
is recognized by its router, so other networks are refused.

Nmap, under Add extras in JARVIS Setup, makes scans more thorough. Without it, JARVIS checks
common ports only.

Targets, results, reports and an activity log stay in `%APPDATA%\JARVIS\security`.
They are not sent to Groq or Gemini.

Google Calendar

April can add, read, change and delete events in the calendar of the active Gmail
account. Set it up once:

1. In the Google Cloud project you use for Gmail, enable the Google Calendar API.
   While the app is in "Testing", your account must be listed as a test user.
2. Say `Connect my calendar` and approve the sign-in in your browser.

While the Google Cloud app is in "Testing", Google ends the sign-in after 7 days, and
April asks you to connect again. Switching the app to "In production" on the consent
screen avoids that. Google then warns that the app is unverified when you sign in.

`Add lunch with Sam tomorrow at 1 pm for 2 hours`

`Add gym every Monday at 7 am` or `Add a holiday on 2 January all day`

`What's on my calendar tomorrow?` or `Am I free on Friday at 5?`

`Move my dentist appointment to 4 pm`, then `Make it 30 minutes`

`Rename the gym event to Workout` or `Cancel my meeting tomorrow`

`Invite sam@example.com to the standup` or `Add a Meet link to my standup`

New events are added at once. April asks yes or no before she changes or deletes an
event, or invites anyone, because Google emails the guests. Inviting needs a full
email address.

April shows a notification and tells you 10 minutes before an event, even while she
sleeps. Say `Alert me 15 minutes before events` or `Turn calendar alerts off`.

Calendar commands are understood on this PC, and events are not sent to the AI.
`Disconnect my calendar` removes the sign-in from this PC.

Weather

April tells you the weather for any town, landmark or postcode, up to 16 days ahead. No key or
setup is needed.

`What's the weather in Tokyo on Friday?` or `Will it rain in Leh tomorrow morning?`

`What's the temperature at the Taj Mahal in Fahrenheit?` or `When is sunset in Oslo?`

The first time you name no place, April asks for your home place and saves it on this PC. Say
`Set my home to Pune`, `What's my home place?` or `Forget my home place` at any time. She always
says which place she found. The city is enough: she takes a wrong or misheard name as the closest real
place, asking the AI what was meant, and picks the
town in your home country when several share a name.

Each answer also opens Google's forecast for that place in a window of its own. Say `Close the
weather window` to close it. The next question replaces it.

Place names go to OpenStreetMap (Nominatim and Photon) and Google, and map positions to Open-Meteo. Answers for your home place are not
sent to the AI. The numbers are a forecast for that exact spot, so a thermometer there can differ a
little. Open-Meteo is free for non-commercial use. Weather data by Open-Meteo.com (CC BY 4.0), places
© OpenStreetMap contributors.

Updates

When April starts or wakes, she says good morning, afternoon or evening and asks whether you
want all the updates. Say `Yes` and she tells you the weather at your home place, how many emails reached your inbox
today and who sent them, your calendar events for the next 30 days, and your pending
reminders. Say `No`, or just give another command, to skip them. `Give me my updates`
works at any time. The updates are not sent to the AI.

Memory

April remembers what you tell her in normal conversation, such as plans, goals, people and
preferences. She asks about it before and after it happens: once you answer the updates
offer, during a chat, or on her own.
On her own she only speaks while she is awake, between 10:00 and 21:00, after 10 quiet
minutes, at most twice a day, and never during a full-screen game or video.

`What do you remember about me?`

`Forget about my exam` or `Forget everything about me`

`Stop remembering` and `Start remembering`

`Stop asking me questions` and `Start asking me questions`

Memories are saved on this PC in `%APPDATA%\JARVIS`. Python from the Microsoft Store keeps that
folder under `%LOCALAPPDATA%\Packages\PythonSoftwareFoundation...\LocalCache\Roaming\JARVIS`. To pick them out, April sends your
conversation to the same AI that answers you. Mail, calendar and screen replies are not used,
and messages that mention passwords, keys or card numbers are skipped.

Reminders

Examples:

`Jarvis, remind me in an hour to call Mum`

`Remind me tomorrow at 9 am to send the report`

`Remind me to call Mum at 5 pm` or `Remind me to pay rent on Friday morning`

`Remind me on 2026-12-31 at 18:00 to review the year`

`Remind me in 30 minutes to check the oven and email me`

Reminders are saved in the operating system's application-data directory and
survive JARVIS restarts. APRIL shows a desktop notification when the reminder
is due.

With the calendar connected, Google also emails you when the reminder is due, even if
JARVIS is closed or the PC is off. APRIL saves the reminder as a small entry in your
Google Calendar for that, so wait until she says it is set before shutting down. To
stop an email, delete that entry in Google Calendar. Without a connected calendar,
the email is only sent while JARVIS is running. For no email, end with `just on my PC`.

To email more people, which only works while JARVIS is running, set `JARVIS_REMINDER_EMAILS` in
your local `.env`. Separate multiple addresses with commas or semicolons:

`JARVIS_REMINDER_EMAILS=me@example.com,partner@example.com`

If it is blank, reminders only go to the connected Gmail account.

The older single-address variable `JARVIS_REMINDER_EMAIL` is also supported.
Gmail must be authenticated and connected.

Never distribute the populated .env.

Start

Run:

start_jarvis.bat

If it says the launcher is not inside a complete JARVIS folder, or that the GUI
directory or Python was not found:

- Start JARVIS from the desktop shortcut, or from the folder where it was installed.
  Do not copy `start_jarvis.bat` elsewhere; it needs the files beside it.
- If setup did not finish, run `setup.bat` in that folder again.

If the GUI cannot start, the launcher says why and JARVIS continues by voice.

JARVIS stays on, awake or asleep, until you close the `JARVIS BACKEND` window. While it
runs, Windows does not go to sleep by itself, but the screen may turn off. On battery this
uses power, so keep the charger connected. If you put the PC to sleep yourself, JARVIS
pauses and connects to the microphone again when the PC wakes. After a crash or a freeze it
starts again by itself, and `.runtime\backend_restarts.log` says when and why.

Backend:

127.0.0.1:8000

GUI:

127.0.0.1:8080

Wake listener:

start_wake_listener.bat

Distribution

Do not include:

.venv\
.env
node_modules\
credentials.json
token.json
OAuth tokens
API keys
machine-specific caches

The setup script recreates the Python environment and GUI dependencies.

JARVIS starts only when you open it. Setup removes any Windows logon task or
Startup folder entry left by an older version. To do that without running setup,
double-click `stop_auto_start.bat`. The wake listener runs only if you start
`start_wake_listener.bat` yourself, and stops when you close its window.
