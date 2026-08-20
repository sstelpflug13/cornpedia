# Getting CPIS into Cornpedia

## Option A — grant Chrome control (fastest if you are logged in)

macOS blocked this session from talking to Google Chrome (`Not authorized to send Apple events`).

1. Open **System Settings → Privacy & Security → Automation**.
2. Find the app that is running Grok (often **Terminal**, **iTerm**, or **Grok**).
3. Enable **Google Chrome**.
4. Reply here: “Chrome access granted”.
5. I will then tab the open CPIS pages and transcribe 2020–2026 inbred/hybrid gaps.

If no dialog appeared, run this once in Terminal while Chrome is open:

```bash
osascript -e 'tell application "Google Chrome" to get URL of active tab of front window'
```

Click **OK** on the prompt.

## Option B — export yourself (no automation)

In CPIS, run the searches you care about (new inbreds since 2020, new hybrids, soon-to-expire, genetic search) and export CSV/XLSX.

Drop files in:

```
cornpedia/data/imports/cpis/
```

Then rebuild:

```bash
python -m cornpedia.ingest.build
```

Useful columns: variety / inbred name, pedigree, patent number, PVP number, dates, heterotic group, hybrid names, other parent.
