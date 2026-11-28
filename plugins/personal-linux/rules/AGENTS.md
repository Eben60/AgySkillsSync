# Linux / WSL Filesystem Safety

- **Safe File Deletion**: **Never** use the `rm` command. Use `gio trash` (or `trash-put` if `trash-cli` is installed) to move files safely to the trash. If neither tool is available or trashing fails (e.g., inside headless Linux/WSL or due to sandbox restrictions), pause and ask the user — **never** fall back to `rm`.
