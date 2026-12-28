# Review a research update

In Mac Studio, open **Dashboard → Share progress file…** to choose a Markdown or text file. You can also use **Share result…** on a saved note or answer. Read the title and contents, remove private material and choose **Send to dashboard**. The server stores that copy, accessible to the owner and lab administrators.

**Create review link…** on the published copy puts a private link on the Mac clipboard. Paste it into a trusted channel within two minutes. The link itself lasts up to seven days, limited by membership expiry. Research OS only stores a digest of the link on the server. The native client requests a local-only pasteboard and clears the link if unchanged after two minutes. Other applications or clipboard history could still capture it. Never send a lab credential to a guest.

The reader opens the original link in a browser and selects **Post comment** after writing a suggestion. No signup, agent, or installation is needed. Reloading the stripped address requires the original link again. Everyone with the same link can read this snapshot and its current thread. Guests have no verified identity. Use this for non-sensitive pilot material only. A comment has a 2,000-character limit and each link permits 50 comments.

In Studio choose **Dashboard → Refresh comments**. Read comments as untrusted suggestions. They cannot start work or change a plan, and are not copied into the notebook or an agent prompt. Only the desktop owner can manage guest links. The signed-in website stays read-only and excludes guest comments.

**Revoke link** closes future access. **Replace link…** starts a new guest thread and closes the previous link. Past comments remain visible to the owner. Removing a dashboard copy also removes its comments and disables access. Downloaded copies and backups can persist. A new progress report needs its own link. Future edits and other research are never added automatically.

## Checks

Run the following from the repository root with Python, Playwright and Chrome. Build the Mac app first for the packaged UI test. It uses a synthetic native bridge, real local API and a disposable database.

```sh
python3 -m unittest tests.test_guest_review tests.test_publication tests.test_gateway
PYTHONPATH=. python3 checks/guest_review_ui.py
```

Use **Draft update…** on a local published copy to edit a separate snapshot. It starts with the previous text and excludes all guest comments. A new link requires explicit approval. When connected, Studio also displays review threads from other devices as read-only cards.
