# Benchmate in a company

For the person who sets up the laptops. Read the last section before you decide.

## Rolling it out

`BenchmateSetup.exe` installs for one person, without administrator rights, into `%LOCALAPPDATA%\Programs\Benchmate`. Run it as that person, from Intune, a login script or by hand:

```
BenchmateSetup.exe /VERYSILENT /SUPPRESSMSGBOXES
```

To remove it, and keep what it remembers:

```
"%LOCALAPPDATA%\Programs\Benchmate\unins000.exe" /VERYSILENT /SUPPRESSMSGBOXES
```

It needs Windows 10 (version 1809) or 11 on a 64-bit processor, 6 GB of disk and 8 GB of memory, or better 16 GB if the AI runs on the laptop.

## Rules for everybody

Put this file on each laptop, as an administrator, so that people cannot change it: `C:\ProgramData\Benchmate\rules.json`

```json
{
  "provider": "local",
  "blocked_folders": ["D:\\Payroll", "D:\\Contracts"],
  "off": ["messages", "commands", "updates"]
}
```

- Any setting from `config.json` can be fixed by its name. People see it under Settings > Privacy and cannot change it. Your private folders are added to theirs.
- `off` switches off whole abilities: `messages` (WhatsApp), `email`, `commands`, `web` (searching, reading pages, downloads), `updates`.
- With `"provider": "local"`, nothing that people ask or open goes to an AI outside the laptop.
- If the file has a mistake, Benchmate does not start and says what is wrong. Rules that are quietly ignored would be worse.

Changes count from the next start.

## What it connects to

| Where | Why | When |
|---|---|---|
| `api.github.com`, `github.com`, `release-assets.githubusercontent.com` | New versions | Once a day, and when somebody clicks Update |
| `pypi.org`, `files.pythonhosted.org` | Parts of a new version | When somebody clicks Update |
| `huggingface.co` and `github.com` | The voice, about 800 MB | Once |
| `ollama.com`, `registry.ollama.ai` | The AI for the laptop, 2 to 5 GB | Once, if chosen |
| `api.groq.com`, `openrouter.ai` or `api.anthropic.com` | The AI, if a web service is chosen | With each request that needs thinking |
| DuckDuckGo, Brave, Bing, and the pages they find | Searching | When somebody asks for it |
| Your mail server | Email | If it is set up |

It opens no port to the network, needs no account, and collects nothing about how it is used.

## What it keeps, and where

| Where | What |
|---|---|
| `%APPDATA%\Benchmate` | Settings, memory, lists, links between files and people, the voice, copies of replaced files, and `actions.jsonl` with every action |
| `Documents\Benchmate` | What it made: boxes, reports, notes |
| Windows password store | Keys and the mail password |

Nothing there is encrypted beyond what Windows does, so use BitLocker as for any other work.

## What it is allowed to do

It runs with the rights of the person, never more. It reads and changes files only in the folders approved in Settings. Sending, deleting, replacing, running a command and pressing buttons such as Buy, Install or Print need a click on a card that shows exactly what will happen. That is checked in the program, not left to the AI. It never pays and never starts a printer.

Web pages, files and messages can contain text that tries to mislead an AI. Such text is marked as data, and the approvals apply whatever it says, but no AI is proof against this. For laptops with sensitive files, use the AI on the laptop and switch off `messages` and `web`.

## Before you decide

- **The installer is not signed.** Windows SmartScreen warns about it, and AppLocker or WDAC may block it. Signing needs a certificate in the name of whoever publishes it.
- **No outside company has audited it.** The code is open, so yours can.
- **It has no central console.** Rules are a file, and logs stay on each laptop.
- **Screen and microphone.** Tell people what it hears and sees, and check the rules where you are, especially for notes of meetings.
- **Engineering answers are aids.** They say what they rest on. They do not replace a check by somebody responsible.
