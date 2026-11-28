# macOS Filesystem Safety

- **Safe File Deletion**: **Never** use the `rm` command. Use the `trash` command instead to safely move files to the trash. If `trash` fails (e.g., due to sandbox restrictions on a new volume), request approval to run `trash` outside the sandbox (`BypassSandbox: true`), or stop and report to the user — **never** fall back to `rm`.
