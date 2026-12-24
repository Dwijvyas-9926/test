# Benchmate

A free brain for your Windows laptop. Press `Ctrl+Alt+Space`, say what you want, and it does it: finds and sorts files, opens programs, researches the web, reads your email, and keeps an eye on your projects and websites. It asks before anything risky.

It runs on an AI on your own laptop. No subscription, no account, and your files stay with you.

![Benchmate asking before it sorts a folder](docs/window.png)

## What makes it different

**What changed?** Your board worked yesterday and today it doesn't. Click **It works** when a project works. When it breaks, click **What changed?** Benchmate compares your code, library and board versions, and serial output with the last time it worked. If nothing changed on the laptop, it says to suspect the hardware.

**It remembers and repeats.** Do something once, click **Save as routine**, and from then on it runs exactly the same way with one word. No AI involved, so it's instant and can't go wrong in a new way. After you've done the same thing three times, it suggests this itself.

**It keeps watch.** Schedules, low battery, a full disk, your website going down, or a board that just crashed.

**It gets by without AI.** Finding files, opening things, briefings, routines, schedules and "what changed" are ordinary code. They work instantly and offline.

## What you can ask

| | |
|---|---|
| Files | "find drop zone", "sort my Downloads", "what does the BME280 datasheet say about voltage" |
| Laptop | "open Arduino and my drone folder", "what's using my memory" |
| Web | "research the best IMU for a small drone", "save the table on this page as a spreadsheet" |
| Web pages | "open this form and fill in my college name" |
| Email | "anything new from my professor", "draft a reply saying Monday works" |
| Projects | "it works, motors spin", "what changed", "record my board" |
| Memory | "remember my board is an ESP32-S3", "what did we find about motors last week" |
| Routine | "every weekday at 8:00 briefing" |

Several tasks can run at once. Each has its own conversation. Research saves a report with numbered sources in `Documents\Benchmate`, and serial recordings become a log and a spreadsheet.

## Setup

You need Windows 10 or 11 and [Python 3.10 or newer](https://www.python.org/downloads/).

1. [Download this project](../../archive/refs/heads/main.zip) and unzip it somewhere permanent.
2. Double-click `setup.bat`. It offers to install [Ollama](https://ollama.com) and a model that fits your laptop (2 to 3.5 GB).

After that, open Benchmate from the Start menu. **Settings** has your folders, projects, websites, email, and starting with Windows.

## Choosing the AI

| | Cost | Good to know |
|---|---|---|
| On this laptop | Free | Private and works offline. Expect 10 to 60 seconds a step without a graphics card. |
| Groq, OpenRouter | Free with daily limits | Faster and smarter. Needs a free key. What the AI reads is sent to them. |
| Claude app | Free or paid Claude plan | See below. The strongest choice for hard tasks. |
| Claude API | Paid per use | Run `.venv\Scripts\pip install anthropic`, then add a key in Settings. |

**With the Claude app.** Click **Settings > General > Use from the Claude app** and restart Claude. Claude can then use Benchmate's tools on your laptop, within your plan's normal limits, and Benchmate still asks you before risky actions. For Claude Code, which needs a paid plan:

```
claude mcp add benchmate -- C:\path\to\benchmate\.venv\Scripts\python.exe -m benchmate.mcp_server
```

Benchmate doesn't drive the claude.ai website or reuse a Claude login. Anthropic's terms don't allow that.

## What it may do

| Action | Asks first? |
|---|---|
| Search and read files in approved folders, check email, search and read web pages | No |
| Open a folder, PDF, picture, text, audio or video file | No |
| Follow a link in its own browser window | No |
| Open a program, website or other file | Yes, or allow it once for good |
| Move, sort, create, replace, recycle or download files | Yes |
| Press buttons and type into web pages, save email drafts, set schedules | Yes |

- Typed commands such as "open arduino" and routines you saved run without asking again.
- It can only touch approved folders: Desktop, Documents and Downloads at first. Password and key files, such as `.env` and `.ssh`, are always off-limits.
- Moves never overwrite. Replaced files are backed up, and deleted ones go to the Recycle Bin.
- It can't send email, type passwords, or run commands of its own.
- Its browser window is separate from yours and has none of your logins or history.
- Keys and the email password are kept in Windows Credential Manager. Every action is recorded in `actions.jsonl`.

**Privacy.** With the AI on this laptop, only web searches, page visits and the connection to your own email leave it. With any other AI, your messages and whatever it reads to answer you go to that service. Files, emails and web pages can contain text written to mislead an AI. Approvals limit the damage, so read them. A tricked AI could still put something it has read into a web search. Add private folders in Settings, or turn web access off.

## Limits

- Small free models make mistakes, especially on requests with many steps. Laptops with 8 GB of memory or less get a smaller one that is noticeably weaker: in testing it called the heaviest motor in a list the lightest. Ask for one thing at a time, or pick a stronger AI.
- It works with files, web pages and opening programs. It doesn't move your mouse around inside desktop programs.
- Web search uses public search pages without a key, which sometimes refuse for a while.
- Scanned PDFs without text can't be read.

## Development

```
pip install -e .[dev]
ruff check .
pytest
python evals/pick_tool.py --url http://localhost:11434/v1 --model benchmate
```

`brain.py` runs tasks and answers simple commands. `tools.py` and `abilities.py` define what the AI can do. `policy.py` decides what is allowed. `project.py` is "What changed?".
