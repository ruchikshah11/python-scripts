# Git Repository Manager

A standalone Python tool for discovering, inspecting and managing multiple local Git repositories. Use the command line for scripting and reporting, or the Tkinter desktop dashboard for interactive work. Both reuse the same Git engine.

**No SharePoint, API key, GitHub REST API, or third-party Python dependency.** Git itself is required.

## Features

| Area | Capability |
|---|---|
| Discovery | Recursive working-tree scan, nested repositories, linked Git worktrees, configurable depth and parallel inspection |
| Status | Current branch, HEAD, upstream, ahead/behind, staged/unstaged files, untracked files, conflicts and rename paths |
| Inspection | Local branches, current branch, upstream, named remotes, recent commits |
| Operations | Fetch all remotes, fast-forward-only pull, non-force push to the current branch's configured upstream, switch/create local branches |
| GUI | Sortable inventory, search, status filters, totals, background Git operations, confirmation prompts and details panel |
| Reports | CSV inventory and detailed JSON inventory (including individual changed paths), exclusive file creation |
| Reliability | Git-command timeouts, clear errors, per-repository scan failure isolation and exit codes |
| Logging | Daily files, per-run CorrelationID, seven-calendar-day retention, debug mode |
| Testing | Standard-library unit tests and real temporary local Git repository integration tests |

## Project structure

```
GitRepositoryManager/
├── GitRepositoryManager.py             # CLI launcher
├── GitRepositoryManagerGUI.py          # GUI launcher
├── README.md
├── requirements.txt
├── .gitignore
├── git_repository_manager/
│   ├── __init__.py
│   ├── __main__.py                     # python -m git_repository_manager
│   ├── core.py                         # Git engine and structured data
│   ├── cli.py                          # argparse command-line interface
│   ├── gui.py                          # Tkinter dashboard
│   ├── logging_setup.py                # Daily logs and CorrelationID
│   └── reports.py                      # CSV/JSON exports
├── tests/
│   └── test_manager.py                 # Unit and integration tests
└── Logs/                               # Created automatically at runtime
```

## Prerequisites

- Python 3.8 or newer (3.12 recommended).
- Git 2.23 or newer (required for `git switch`).
- Tkinter/Tcl/Tk for the GUI. It is normally included with Windows Python. On Debian/Ubuntu, the system package is usually `python3-tk`. CLI use does not require Tkinter.
- Access to the local repository files. Network operations also require working Git credentials and network access.

Windows PowerShell:

```powershell
python --version
git --version
python -m tkinter
```

The last command opens the standard Tk demonstration window; close it before continuing.

## Installation in python-scripts

Extract the ZIP and copy the entire `GitRepositoryManager` folder into:

```text
D:\Projects\Git\python-scripts\Projects\GitRepositoryManager
```

Keeping the CLI and GUI in one standalone project avoids fragile relative imports across the repository's Projects and DesktopApps folders. The launchers follow the existing PascalCase naming style; the shared package uses standard lowercase Python naming.

```powershell
cd "D:\Projects\Git\python-scripts\Projects\GitRepositoryManager"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe GitRepositoryManager.py --help
```

The virtual environment is optional because there are no third-party dependencies. On macOS/Linux use `python3` and `.venv/bin/python` instead.

## CLI examples (Windows PowerShell)

All examples assume your terminal is in the extracted project folder.

### Scan and inspect

```powershell
python GitRepositoryManager.py scan "D:\Projects\Git"
python GitRepositoryManager.py scan "D:\Projects\Git" --depth 3 --workers 4
python GitRepositoryManager.py status "D:\Projects\Git\python-scripts"
python GitRepositoryManager.py branches "D:\Projects\Git\python-scripts"
python GitRepositoryManager.py history "D:\Projects\Git\python-scripts" --limit 10
python GitRepositoryManager.py remotes "D:\Projects\Git\python-scripts"
```

Depth 0 inspects only the selected root; depth 1 includes its immediate children. Discovery skips common build/virtual-environment directories, directory symbolic links and Windows reparse-point directories. The selected root itself is resolved. A normal Git working tree has a `.git` directory or file. Bare repositories are out of scope.

A scan does not fetch from the network. Ahead/behind values compare against locally known upstream references, so use fetch to update them. Untracked directories may appear as a single status entry. A file may be both staged and unstaged; these totals are independent, not mutually exclusive. Repositories with no upstream show unknown values rather than zero.

### Reports

```powershell
python GitRepositoryManager.py scan "D:\Projects\Git" --output inventory.csv
python GitRepositoryManager.py scan "D:\Projects\Git" --output inventory.json --json
python GitRepositoryManager.py status "D:\Projects\Git\python-scripts" --json
python GitRepositoryManager.py history "D:\Projects\Git\python-scripts" --json
```

JSON includes change records with rename source paths; CSV contains one summary row per repository. Both exports refuse to overwrite existing files. Select a different filename on subsequent exports. CSV fields with common spreadsheet formula prefixes are escaped. Local paths and filenames can be sensitive, so review reports before sharing or committing them.

### Manage local branches and synchronize

```powershell
python GitRepositoryManager.py fetch "D:\Projects\Git\python-scripts"
python GitRepositoryManager.py pull "D:\Projects\Git\python-scripts"
python GitRepositoryManager.py push "D:\Projects\Git\python-scripts"
python GitRepositoryManager.py create-branch "D:\Projects\Git\python-scripts" feature/git-manager
python GitRepositoryManager.py switch "D:\Projects\Git\python-scripts" main
```

Pull, push, switch and create-branch prompt for confirmation. Use `--yes` only when you intentionally want to run that operation without a prompt, e.g. after reviewing the branch and destination.

```powershell
python GitRepositoryManager.py switch "D:\Projects\Git\python-scripts" main --yes
```

New branches are local only and have no upstream by default. Set one yourself using Git when ready, for example `git push -u origin feature/git-manager` from the intended repository. The manager's push command purposely requires an existing upstream.

### Global CLI flags

Place global flags before the subcommand.

```powershell
python GitRepositoryManager.py --verbose --timeout 180 scan "D:\Projects\Git"
python GitRepositoryManager.py --log-dir "D:\GitManagerLogs" status "D:\Projects\Git\python-scripts"
python -m git_repository_manager --version
```

| Flag | Default |
|---|---|
| `--timeout` | 120 seconds per Git subprocess (not per entire scan) |
| `--log-dir` | `Logs/` inside this project |
| `--verbose` | Off; enables operation-level debug logging |

Exit statuses: `0` success; `1` operation failure, cancellation, or scan with at least one repository error; `2` argparse syntax error; `130` Ctrl+C interruption. A successful scan with no repositories returns 0. Inaccessible directories encountered during discovery are skipped and logged as warnings.

## Desktop application

```powershell
python GitRepositoryManagerGUI.py --root "D:\Projects\Git"
# Equivalent, with global flags available:
python GitRepositoryManager.py --verbose gui --root "D:\Projects\Git"
```

1. Browse to your Git workspace and set the depth.
2. Select **Scan**. Git status reads run in parallel and the interface stays responsive.
3. Search, filter or click column headings to sort repositories.
4. Select a row to view status. Choose **Inspect / refresh** (or double-click) for branches, remotes and recent commit history.
5. Use **Fetch**, **Pull**, **Push**, **Switch branch…**, or **New branch…** on the selected repo. Mutating operations require confirmation except fetch (which updates local remote-tracking references).
6. Select **Export inventory…** to save the complete latest scan, not just currently filtered rows.

The application deliberately handles one interactive Git action at a time. Closing while an action is underway is blocked until it finishes. No permanent GUI database is used; scan again after reopening.

## Logging and errors

Logs are created automatically, e.g.:

```text
Logs/GitRepositoryManager-2026-12-22.log
2026-12-22 16:35:00,000 | INFO     | CorrelationID=3a7f... | CLI started: scan
2026-12-22 16:35:01,000 | INFO     | CorrelationID=3a7f... | Inventory completed: 4 repositories, 0 errors
```

The examples are illustrative, not actual test logs. Each program launch has a unique ID, shared by its GUI worker threads. The log handler switches files at local midnight and cleans expired manager logs older than six previous calendar dates at startup/rotation (seven dates including today). It does not remove unrelated logs. Errors shown to the user include helpful Git diagnostics; common credential patterns are redacted. Git stderr/stdout and remote URLs are not logged. Logging excludes `Logs/` from version control.

### Safety and scope

- Use only repositories you trust. Git can execute configured hooks, filters and credential helpers; this program is not a security sandbox.
- All commands run with argument arrays; no shell command construction.
- Pull uses fast-forward-only mode with no autostash/rebase. Pull, push and branch changes refuse dirty working trees and in-progress merge/rebase/cherry-pick/revert states.
- Push explicitly targets the selected branch's existing configured upstream and does not use force, mirror, follow-tags or recursive submodule pushes.
- No hard-reset, file deletion, automatic commit, force-push, branch deletion or auto-merge support. Fetch still changes remote-tracking refs according to the repository's Git configuration.
- Git terminal prompting is disabled for unattended operation; existing SSH agents or credential-manager credentials are used. Configure credentials outside this tool. External Git helpers may have their own behavior.
- After a failed or timed-out operation, inspect the repository before retrying; Git may have already updated refs or files before the failure.
- Do not run competing Git mutations on the same working tree in another process. Safety checks are not an interprocess lock.
- No hosted GitHub account changes are made unless you explicitly invoke a push to an already configured remote. Push obeys Git's remote permissions.

### Common problems

| Error | What to do |
|---|---|
| Git not found | Install Git and restart your PowerShell session. Check `git --version`. |
| Select a Git working-tree root | Select the folder containing .git, not an arbitrary subfolder. |
| Working tree is not clean | Review changes; commit or stash intentionally using Git. |
| Upstream is required | Configure the intended upstream in Git. |
| Fast-forward-only pull fails | Review local/remote divergence, then reconcile manually in Git. |
| Authentication failure | Check credentials, SSH agent, and access with normal Git tools. |
| Report already exists | Choose a new filename. |
| Tkinter unavailable or no display | Install Tcl/Tk support and start the app from a graphical session. CLI can still be used. |

## Tests

```powershell
python -m unittest discover -s tests -v
python -m compileall -q GitRepositoryManager.py GitRepositoryManagerGUI.py git_repository_manager
```

Integration tests create isolated temporary working and bare repositories and perform real local fetch/pull/push, branch operations, worktree discovery, rename inspection, divergent-history rejection, and CLI/report validation. They do not require internet or touch your existing repositories. Parser, logging and report tests run without Git.

**Verification:** tested in Linux with Python 3.12 and Git 2.56.1. The GUI sources compile; a graphical desktop is not available in the test environment, so interactive layout, Windows Tk behavior, authentication prompts, hosted remotes and older Python/Git versions have not been exercised. Check your Windows GUI locally with the launch command above.

## Repository conventions

- SYNOPSIS / DESCRIPTION / EXAMPLE / NOTES module docstrings
- Shared functions between CLI and GUI instead of duplicate Git implementations
- `pathlib` for paths, clear dependency checks, nonzero failure codes, and error logging
- Daily logs, seven-day retention, and CorrelationID
- Project README and local unit/integration tests
- After adding the folder, regenerate your repository's `INDEX.md` using its existing `generate_index.py` workflow instead of editing the generated index manually.
