# Putting HoneywellEKFS on GitHub

## What goes in
- `src/honeywell_nav/` (EKF/INS code), `tests/`, `tools/` (capture_allan.py etc.), `firmware/` (Arduino sketches)
- Design notes: move the ~50 top-level .md files into `docs/`
- `deliverables/` only if it is small reports/plots (no raw CSV)
- New: `README.md`, `.gitignore`, `requirements.txt`

## What stays out (.gitignore)
- Raw IMU/Allan recordings, logs, satellite raw data, zips
- `Team_Export` (~5.3 GB) and `Previous_Team` (~1.7 GB)
- Reason: GitHub blocks files over 100 MB and repos should stay under ~1 GB. Raw data already lives on Drive; link it from the README.
- Git LFS only if a few medium files (say 50 to 500 MB) really must be versioned. Free LFS is 1 GB storage / 1 GB bandwidth per month.

## Suggested layout
```
HoneywellEKFS/
  README.md  .gitignore  requirements.txt
  src/honeywell_nav/
  tests/
  tools/
  firmware/HoneywellAllan/ ...
  docs/
  data/sample/      (tiny example CSVs only)
```

## Steps
1. Install GitHub Desktop (desktop.github.com). It includes Git. Or in PowerShell: `winget install Git.Git`.
2. Sign in to GitHub in GitHub Desktop.
3. Put the repo outside OneDrive (for example `C:\Code\HoneywellEKFS`). OneDrive syncing a `.git` folder can corrupt it.
4. Copy the code folders there, add `.gitignore` (rename gitignore.txt) before the first commit.
5. GitHub Desktop: File > Add local repository > "create a repository" > check the file list has no big data > Commit.
6. Publish repository > keep "private" checked (Honeywell sponsor work).
7. Add teammates under Settings > Collaborators.
