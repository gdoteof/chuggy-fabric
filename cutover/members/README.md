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
in order, as the user the runner runs as: not root, and not with `sudo`. If
the script says it found no pool file, the runner runs as another user here:
tell the person, and stop.

1. Download the script into a folder of its own, and read it before running
   it. It is about 650 lines of Node, with no dependencies:

       dir=$(mktemp -d)
       curl -fsSL -o "$dir/switch-to-chug-gy.mjs" \
         https://raw.githubusercontent.com/gdoteof/chuggy-fabric/main/cutover/members/switch-to-chug-gy.mjs

   It needs Node 18 or later. If `node` on PATH is older or missing, use the
   one the runner runs on: on Linux, `systemctl --user cat 'chuggy-linux*'`
   shows it in `ExecStart`; on a Mac, the `ProgramArguments` of
   `~/Library/LaunchAgents/chuggy-darwin.*.plist`.

2. Run it without arguments. It changes nothing, takes seconds, and prints,
   for each pool file, what it would change and which service it would
   restart and why:

       node "$dir/switch-to-chug-gy.mjs"

3. Show the person that output, and wait for their go-ahead. Tell them that
   any chat host it would restart ends the chat sessions running on it. A
   line that says `left as it is` is a file it will not touch: that is not a
   reason to stop, and Geoff looks at it afterwards.

4. Run it with `--apply`, keeping its output in a file:

       node "$dir/switch-to-chug-gy.mjs" --apply 2>&1 | tee "$dir/output.txt"

   It can take several minutes: each service it restarts gets up to half a
   minute to come up, a runner's check up to three minutes, and a chat host's
   up to a minute and a half. Give the command a timeout of 20 minutes, or
   run it where it can finish. It prints each file's result as it goes, and
   running it again is safe: it changes no file already switched, and
   restarts a service only where it still runs the old addresses or has
   stopped on a failure.

5. Give the person everything the output prints from the line `---- send
   Geoff everything from here down ----` on, to send to Geoff. It holds no
   credential. Its last line says whether anything needs him.

6. If you reach chuggy through its MCP server (`chuggy-linux mcp` or
   `chuggy-darwin mcp`) and its `--site` is `https://chuggy.vteng.io`, ask the
   person whether to change it to `https://app.chug.gy`. In Claude Code,
   `claude mcp list` shows each server's command and arguments; do not run
   `claude mcp get`, which prints the server's environment, where a token can
   be. To change it, remove the server and add it again under the same name
   and scope (`-s`), with the same arguments but `--site`. The person then
   signs in again when the server asks.

Do not:

- print, paste or upload a pool file, a sign-in file, or anything else under
  `~/.config/chuggy`: they hold the machine's credentials;
- register a runner or chat host again, delete a pool file, or edit one by
  hand. Registering again makes a second runner beside the first;
- try to fix what a line marked `left as it is`, `FAILED`, `did not restart`,
  `restarted, then` or `restart it` reports. Send Geoff the output: those are
  his to look at.
