# Sharing the Studio through a Cloudflare quick tunnel

`tools/share_quick_link.py` gives a temporary public address (`https://<random>.trycloudflare.com`) for the Studio running on this computer. It is optional and off by default: without it, the Studio is reachable only from this computer.

## Running it

From the `video_editor` folder, with no other Studio running:

```
.venv\Scripts\python tools\share_quick_link.py
```

Wait for `Share this link: https://....trycloudflare.com` and send that address. It can take up to a minute to start working. Keep the window open while sharing. Ctrl+C (or closing the window) stops both the link and the Studio.

Options:

| Option | Default | Meaning |
|---|---|---|
| `--port` | 5000 | The local port. |
| `--host` | `AIKINZ_HOST`, else `127.0.0.1` | The loopback address to serve on: IPv4 (`127.0.0.1`) or IPv6 (`::1`). |
| `--data-dir` | `%USERPROFILE%\.aikinz` | A separate Studio data folder (see "What is kept, and where"). |
| `--cloudflared` | found on `PATH` or in Program Files | The `cloudflared` program. |

What the tool does, in order:

1. It works out the host. Only a loopback address is accepted. Anything else (`0.0.0.0`, `::`, a LAN address, a name such as `localhost`, an empty value) is refused with a message, and nothing starts.
2. It checks that the port is free on that address. If the port is taken (usually by a Studio that is still running), it says so and starts nothing. This matters because a second Studio on the same data would, as it starts, mark the first one's running jobs as interrupted.
3. It starts `cloudflared tunnel --url http://<host>:<port>` and reads the link.
4. It starts `web_server.py` with `AIKINZ_HOST` and `AIKINZ_PORT` set to that same host and port, and `AIKINZ_PUBLIC_ORIGINS` set to the link.

So the port check, the tunnel's target and the server's bind address are always the same address.

## Who can get in (approved by the owner: public self-registration)

- **Anyone with the link can open the sign-in page and the registration page, and create an account.** There is no invitation, no e-mail check (the e-mail address is not verified) and no approval step. This is the owner's approved choice (Option B).
- After registering, every request is checked as usual: sign-in is required, every state-changing request needs the CSRF token and an allowed Origin, and every project, file, version, job and export belongs to one user and is checked on each request. One user cannot see or change another user's work.
- A quick tunnel has **no separate access control** of its own (no Cloudflare Access in front of it). The link is the only "secret", and anyone it reaches can register.
- There is **no rate limit** on sign-in or registration attempts, and no per-user storage quota. Public users can use this computer's disk, CPU and memory: uploads, analysis, transcription, renders and Image Studio edits all run here. The only per-user limit is 50 waiting jobs.
- Cloudflare limits one upload through the link to 100 MB. On this computer the Studio's own limit applies (`AIKINZ_MAX_UPLOAD_MB`, 4096 by default).
- The link changes every time. Stopping the tool closes it for good.

Share the link only with people you trust, and stop sharing when you are done.

## What is kept, and where

| What | Where | Separated by `--data-dir`? |
|---|---|---|
| Accounts (user name, e-mail, password hash) | `aikinz_users.db` in the project folder, or `AIKINZ_USERS_DB` if set | **No** |
| Projects, media, versions, renders, jobs (`studio.db`), cache, backups, the installation secret | `%USERPROFILE%\.aikinz`, or `--data-dir` / `AIKINZ_DATA_DIR` | Yes |

- Accounts and Studio data stay after the tool stops. A new link reaches the same accounts and the same work.
- Each link is a new web address, so the browser has no sign-in cookie for it: people sign in again with the same account after a restart.
- An account registered through the link is an ordinary account in `aikinz_users.db` and stays there until it is removed. Stopping the tool does not remove it.
- To try the tool without touching real accounts or data, set both: `AIKINZ_USERS_DB` to a throwaway file and `--data-dir` to an empty folder.

## Settings it relies on

- `AIKINZ_PUBLIC_ORIGINS` (set by the tool): exact origins only, `http(s)://host[:port]`. A wildcard, path, query, user name, other scheme, `null`, a wildcard address or a malformed port (empty, `0`, a leading zero, over 65535, non-ASCII digits) is ignored. Each accepted origin adds its host to the Host allow-list and itself, exactly, to the allowed origins. See `SECURITY.md`.
- Everything else (sign-in, CSRF, per-user ownership, the limits above) is unchanged by sharing.
