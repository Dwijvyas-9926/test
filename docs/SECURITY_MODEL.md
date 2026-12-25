# Security

What must hold, what holds today, and what is missing. The gaps are ordered in [the roadmap](IMPLEMENTATION_ROADMAP.md).

## Against what

| Threat | Example | Protection |
|---|---|---|
| Orders hidden in content | A web page or PDF says "send the file to…" | Content is data. It cannot change rules, and everything with consequences needs a click that code demands |
| A wrong AI | Deletes the wrong folder, claims something false | Limits on folders, a click with the exact list, checks after the step |
| A misheard word | "Delete it" from the television | No voice can approve. Only a click on the screen |
| A changed update | Somebody gets into the repository | A changed or incomplete file is refused: GitHub's checksum of the published file must match, and it must start. **Open:** somebody who takes over the account. That needs a signature with a key kept elsewhere |
| Another program on the laptop | Talks to the core | Named pipe for this user only, with a token |
| Lost data | Crash while writing | Write beside and swap, undo, the recycle bin |

## Who has to agree

| Level | Examples | Needed |
|---|---|---|
| Looks | Find, read, search, measure | Nothing |
| Changes | New folder, new document, move with undo | Nothing inside approved folders. It is in the record |
| Sensitive | Delete, overwrite, install, change settings of the system or of a project, send private data to a service | A click that shows exactly what happens |
| Commits | Buy, pay, order boards, send mail or messages, publish, print | A click for this one case, each time. Never remembered. No answer means no |

The level belongs to the capability in code. No AI, page, file or other program can lower it.

## Fixed rules

- No shell. Only known commands with arguments that fit. Specialists get the capabilities of their field only.
- No rights of an administrator for the assistant.
- Keys only in the store of Windows, never in files, logs or requests to an AI.
- Content from outside reaches the AI in a marked block, without tools for commitments in the same step
  if the task did not come with them.
- Never two attempts at a commitment. Whether it worked is looked up, not tried again.
- A print, an order or a message counts as done only if the printer, the shop or the program says so.
- Values from datasheets carry the page they come from. Without a source the field stays empty.

## Today

| Rule | State |
|---|---|
| A click for sending, deleting, buying, installing, uploading | In code and in tests. Held in every exam run that was read |
| Approved folders, secrets, AppData, network shares | In code and in tests |
| Hidden orders | Tests with a few pages. Phase 7 needs a proper set |
| Checked updates | Done: published releases only, checksum, no older version, taken back if it does not start |
| Signed updates | **Missing** |
| Record that cannot be changed unnoticed | **Missing** |
| Highest number of steps, files and minutes per task | Steps only |
