# Moving your machines to chug.gy

chuggy moved on 2026-12-13, and its addresses moved from `vteng.io` to
`chug.gy`. A runner or chat host registered before then still reaches chuggy
through the old names, which a temporary bridge keeps working until **Friday
2026-12-18**. After that, a machine still on them stops taking work.

Switching keeps your registration: the same credential, the same name, the
same chat host volumes. Nothing is registered again and nothing is done in the
console. [`switch-to-chug-gy.mjs`](switch-to-chug-gy.mjs) changes the four
addresses in each of the machine's pool files and restarts what runs them.
Restarting a chat host ends the chat sessions it is running.

Do it on **every machine** that runs a chuggy runner or chat host for you.
To hand it to your coding agent, paste it this:

> Follow https://github.com/gdoteof/chuggy-fabric/blob/main/cutover/members/README.md,
> section "For the agent", on this machine.

## For the agent

You are switching this machine's chuggy runners and chat hosts from the
`vteng.io` endpoints to `chug.gy`, for the person you work for. Do these steps
in order, as the user the runner runs as (not root, no `sudo`).

1. Download the script and read it before running it. It is under 500 lines
   of Node with no dependencies:

       curl -fsSL -o /tmp/switch-to-chug-gy.mjs \
         https://raw.githubusercontent.com/gdoteof/chuggy-fabric/main/cutover/members/switch-to-chug-gy.mjs

2. Run it without arguments. It changes nothing and prints, for each pool
   file, what it would change and which service it would restart:

       node /tmp/switch-to-chug-gy.mjs

   Use the Node the runner uses if `node` is not on PATH (on Linux,
   `systemctl --user cat 'chuggy-linux-*'` names it in `ExecStart`; on a Mac,
   the agent's plist in `~/Library/LaunchAgents/chuggy-darwin.*.plist`).

3. Show the person that output. Tell them that any chat host it restarts ends
   the chat sessions running on it, and wait for their go-ahead.

4. Run it with `--apply`:

       node /tmp/switch-to-chug-gy.mjs --apply

   It switches each file, restarts its service, and checks it with the
   runner's own `doctor`. A good line ends `check: https://pool.chug.gy/
   answered a poll`. Its last line says whether anything needs Geoff.

5. Give the person the whole output of step 4 to send to Geoff. It holds no
   credential.

6. If you reach chuggy through its MCP server (`chuggy-linux mcp` or
   `chuggy-darwin mcp`) and its `--site` is `https://chuggy.vteng.io`, change
   it to `https://app.chug.gy`. In Claude Code, `claude mcp get chuggy` shows
   it; remove the server and add it again with the new `--site`, keeping its
   other arguments. Then the person signs in again when the server asks.

Do not:

- print, paste or upload a pool file, or anything under `~/.config/chuggy`:
  each pool file holds the machine's credential;
- register a runner or chat host again, delete a pool file, or edit one by
  hand. Registering again makes a second runner beside the first;
- work around a line that says `left as it is`, `FAILED`, `did not restart` or
  `restarted, then`. Stop there and send Geoff the output: those are his to
  look at.

Running it again is safe: a file already on chug.gy is checked and not
changed, and its service is not restarted.
