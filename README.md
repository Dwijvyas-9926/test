# Benchmate

A desktop assistant for people who build hardware. It works on your own Windows laptop, and it asks before it changes anything.

This is version 0.1, the foundation: files, programs and web research. The hardware tools come next.

## What works now

- Press `Ctrl+Alt+Space` anywhere and type what you want.
- Find files by name, folder, or the text inside code and notes. PDFs and Office files are found by name only for now.
- Open folders, files, programs and web pages, in the browser you choose.
- Sort, rename, create and recycle files.
- Research a topic on the web and answer with links.

## Setup

You need Windows 10 or 11 and [Python 3.10 or newer](https://www.python.org/downloads/).

1. Sign in to the Claude API, which charges for use. Either:
   - `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`
   - or create an API key and save it as a Windows environment variable called `ANTHROPIC_API_KEY`. Search the Start menu for "environment variables" to do this.
2. Double-click `setup.bat`. The first run takes a minute or two.

To start it again later, run `setup.bat` again.

## What it may do

| Action | Asks first? |
|---|---|
| Search, list and read files in approved folders | No |
| Open a folder, PDF, picture, text, audio or video file | No |
| Search the web and read web pages | No |
| Open any other type of file, a program or a web address | Yes |
| Move, rename, create, replace or recycle files | Yes |

- **Approved folders** are Desktop, Documents and Downloads at first. It cannot touch files anywhere else.
- Password and key files, such as `.env` and `.ssh`, are always off-limits.
- Moves never overwrite. Replaced files are backed up, and deleted ones go to the Recycle Bin.
- It cannot run commands or scripts of its own.
- Every action is recorded in `actions.jsonl`.

**Privacy.** The search index stays on your laptop. Your messages, the search results, and any file it reads to answer you are sent to the Claude API. Web pages and files can contain text written to mislead an AI. Approvals limit the damage, but a tricked assistant could still put something it has read into a web search. Add private folders to `blocked_folders`, or turn `web` off.

## Settings

"Settings and log" opens `%APPDATA%\Benchmate`. Edit `config.json`, then quit and restart.

| Setting | Meaning |
|---|---|
| `folders` | Folders it may use. Write `\\` for each backslash. |
| `blocked_folders` | Folders inside those that stay off-limits |
| `hotkey` | For example `ctrl+alt+space` or `win+shift+j` |
| `model`, `effort` | Which Claude model, and how hard it thinks (`low` to `max`). Lower costs less. |
| `web` | `false` turns off web research |

## Roadmap

1. Several tasks at once, saved research reports, and working inside web pages
2. Hardware: datasheet tables with page numbers, serial logging, and flashing boards
3. Email summaries and drafts, and website checks

## Development

```
pip install -e .[dev]
pytest
benchmate-cli
```
