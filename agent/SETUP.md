# Setting up the design agent (checklist)

For the helper who installs it, in this order. Claude (Desktop, on the user's PC) can also read this file
and do the steps marked **[Claude can do]** once step 8 works.
Updated 20 Dec 2026. Tested on a Windows laptop on 18 Dec.

## A. Accounts (before you go)
1. The user's Claude account with **Claude Pro**.
2. **fal.ai** account: add credit and turn on **auto top-up** (fal.ai/dashboard/billing). Create an API key (fal.ai/dashboard/keys, API scope) and keep it for step 6. Never paste it in a chat.

2a. **GitHub read-only key** (private repository only): github.com > Settings > Developer settings > Personal access tokens > Fine-grained tokens > Generate. Repository access: only `design-agent`; Permissions: Contents = Read-only; expiry as long as allowed (renew it when it expires and run install.bat again). Keep it for step 6.

## B. The user's PC (Windows 11)
3. Turn on **Virtual Machine Platform** (Windows Features) and make sure virtualization is on in the BIOS; restart. Needed by Claude Desktop's own workspace. (Risk from research: some Windows 11 Home PCs fail here; if so, tell Claude.)
4. Install **Claude Desktop** and sign in with the user's account.
5. Get the folder: on GitHub **Code > Download ZIP** and unzip it to a dedicated place, e.g. `C:\Users\<user>\Design Agent`.
6. Double-click **`install.bat`** in that folder. It installs Python (via winget) if missing, the packages, asks for the fal key (saved in `.env`), writes `settings.json` with the user's Downloads, installs Git and links the folder to GitHub: when asked, paste the read-only key from step 2a (no GitHub account needed on that PC), and puts the folder path on the clipboard for step 8.
7. (Only if `install.bat` failed) do it by hand: Python from python.org with "Add to PATH"; `py -m pip install -r requirements.txt`; copy `.env.example` to `.env` with the key; copy `settings.example.json` to `settings.json` with the user's Downloads.
8. Install the **design-tools** extension: Claude Desktop > Settings > Desktop app > Extensions "Manage" > Advanced settings > Extension Developer > "Install Extension…", pick `extension\design-tools.mcpb`. In the extension's settings, paste the folder as a **full path** (install.bat copied it) (e.g. `C:\Users\<user>\Design Agent`); the picker/default didn't work on the laptop. Status must show **Running**.

8a. **No permission prompts for the user.** All file work (changing and deleting inside the Design Agent folder, saving to Downloads) runs through design-tools on Windows itself, so the sandbox's delete/folder prompts never come up. What can still ask is Claude Desktop approving the Design Tools tools: in Settings > Extensions > Design Tools (and/or the first time each tool is used in step 12), set every tool to **Always allow**. Do this yourself during step 12 so the user never sees it. [CHECK: exact menu wording on their version; if a prompt still appears from the phone, tell Claude which one.]

## C. The user's project in Claude
9. Do **not** add the old "dtf-designer" / "dtf-final-touch" skills to the user's account (they point Claude to an older toolkit folder).
10. Create a project (e.g. "Designs", in the user's language) and paste `agent/project-instructions.md` into its instructions. That is all the project needs; the rest is read from the folder.
10a. **Setup interview** (you, not the user): in that project write "setup". The agent asks you about the user one question at a time (name, language, who to contact in extreme cases, printer, default sizes, settings) and saves it in `learning\profile.md`, which stays on this PC only.

10b. **Reference library (optional, recommended).** Copy your reference folders (logos, fabrics/patterns, characters) onto this PC, then in the project ask the agent: "import the folder <path> into the library as logo" (kinds: logo, fabric, character, inspiration). It runs `dtf.py library import`; pictures with meaningless names (e.g. "download (12)") get the tag `to-describe`: ask the agent to "describe the to-describe pictures" once, and it looks at them and names/tags them. Finished designs are added automatically from then on. The library stays in the `library` folder on this PC (not on GitHub; back it up with `learning`).

## D. Check (in that project, from Claude Desktop)
11. **[Claude can do]** Ask: "run fal-status and list_files downloads". Expect `FAL_KEY present` and the user's Downloads path.
12. **[Claude can do]** Send a design with "put a white outline around it" in the user's language. Expect: reply only in that language, preview shown, file saved to Downloads only after you say it's good, 1 px margin, 300 DPI, simple name.
13. From the user's **phone** (Claude app, same account, PC on and Claude Desktop open): repeat step 12. Passed on a test laptop/phone, 18 Dec.

## Keeping it running
- **New version:** after you push to GitHub, double-click `update.bat` on the user's PC (or remotely), then close Claude Desktop fully and reopen it. It never touches `.env`, `settings.json`, `learning\lessons.md`, `learning\history.md`, `library\` or `assets\`.
- Claude Desktop must stay open on the PC for phone requests to reach it.
- Intermediate files go to `assets\output\work`; the agent clears ones older than 7 days (`dtf.py clean-work`).
- What the user likes is learned in `learning\lessons.md` on their PC only (not on GitHub; back it up now and then).
