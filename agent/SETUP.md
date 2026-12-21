# Installing the design agent

For the helper who installs it on the user's Windows PC. About 30 minutes.
The user does nothing technical: you do every step below.
Updated 21 Dec 2026.

## Before you go

1. The user's Claude account has **Claude Pro**.
2. A **fal.ai** account with credit and **auto top-up** on (fal.ai/dashboard/billing),
   and an API key (fal.ai/dashboard/keys). Keep the key for step 6. Never paste it in a chat.
   Optional: a second key with the **BILLING** preset, so the agent can tell what each
   design really cost (`dtf.py costs`); the installer asks for it after the first key.
3. **Moving from another PC** (for example the one you built and tested on)? On install day,
   close Claude Desktop there and copy these from its Design Agent folder to a USB stick
   (or zip them and send them to yourself):
   - `learning\profile.md`, `learning\lessons.md`, `learning\history.md`
   - the whole `library` folder

   That is everything the agent knows about the user: who they are, their words, taste,
   past designs and reference pictures. Copy nothing else (`.env` and `settings.json`
   belong to each PC).

## On the user's PC

4. **Windows Features > Virtual Machine Platform**: turn it on and restart.
   (Claude Desktop needs it. If it fails, check that virtualization is on in the BIOS.)
5. Install **Claude Desktop** and sign in with the user's account.
6. On GitHub, **Code > Download ZIP**. Unzip it to `C:\Users\<user>\Projects\Design Agent`.
   Double-click **`install.bat`** there. It installs everything and asks three things:
   - **fal key**: paste it.
   - **Where finished designs go**: Enter = Downloads, `2` = a `ready` folder in the
     Design Agent folder, or paste a folder. If you copied a profile, pick the folder
     it names.
   - **GitHub key**: just press Enter.

   At the end it copies the folder path and opens the `extension` folder.
7. **Copied a profile in step 3?** Paste `profile.md`, `lessons.md`, `history.md` into
   `learning\` and the `library` folder into the Design Agent folder. Choose **Replace**
   when Windows asks.
8. **Add the Design Tools extension.** In Claude Desktop: Settings > Desktop app >
   Extensions **Manage** (or Settings > Extensions). Drag `design-tools.mcpb` from the
   folder that opened onto that page, then **Install**. When it asks for the
   **Design Agent folder**, paste (Ctrl+V) the path. It must show **Running**.
   Then set every Design Tools tool to **Always allow**, so the user never sees a
   permission question.

## In Claude

9. Create a project (for example "Designs", in the user's language) and paste everything
   in `agent\project-instructions.md` below the first line into its instructions.
   Don't add any older "dtf-designer" skills to this account.
10. **No profile copied?** In that project write `setup`. The agent asks you about the user
    one question at a time and saves the answers on this PC.

## Check (in that project)

11. Ask: "read learning/profile.md and tell me in one line who you work for and where
    finished designs go". It must answer from the profile.
12. Send a design and ask, in the user's language, for a white outline around it. Expect a
    reply only in that language, a preview, and the file saved only after you say it's good.
    If any permission question appears, choose Always allow.
13. Do step 12 again from the user's **phone** (Claude app, same account, PC on and
    Claude Desktop open).

## Afterwards

- **Updates:** double-click `update.bat`, then close Claude Desktop fully (also from the
  tray) and open it again. It never touches the profile, the library, `.env` or `settings.json`.
- Claude Desktop must stay open on the PC for phone requests to reach it.
- **Back up** the profile now and then: the same copy as step 3.
- Temporary files (everything in `temp`) are deleted by themselves after 30 days.
  The finished-designs folder and the library are never touched.

## Only if needed

- **install.bat failed:** install Python from python.org (tick "Add to PATH"), run
  `py -m pip install -r requirements.txt`, copy `.env.example` to `.env` and put the key
  after `FAL_KEY=`, copy `settings.example.json` to `settings.json` and set `ready_dir`
  (leave it out for Downloads).
- **No drag-and-drop on the Extensions page** (older Claude Desktop): Extensions >
  Advanced settings > Extension Developer > "Install Extension…".
- **More reference pictures later:** copy the folder to the PC and ask the agent
  "import the folder <path> into the library as logo" (or fabric, character, inspiration).
  Pictures with meaningless names get the tag `to-describe`; ask the agent once to
  "describe the to-describe pictures".
- **Repository made private:** create a read-only GitHub key (github.com > Settings >
  Developer settings > Fine-grained tokens, only `design-agent`, Contents = Read-only) and
  paste it when install.bat asks.
- **Change where finished designs go:** edit `ready_dir` in `settings.json`.
