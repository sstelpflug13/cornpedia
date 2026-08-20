# Grant Chrome access (macOS)

Cornpedia’s agent needs **Automation** permission to read the CPIS tab
already open in Google Chrome. This is a one-time macOS toggle.

## Fast path (if a popup appears)

A dialog like **“Grok would like to control Google Chrome”** may appear.
Click **OK**. Then tell me “granted”.

## If you cannot find the toggle

1. Open **System Settings** (Apple menu → System Settings).
2. Click **Privacy & Security** in the left sidebar.
3. Scroll to **Automation** (sometimes under a “Privacy” group).
4. In the list, find the app that is running this session — usually one of:
   - **Grok**
   - **Terminal**
   - **iTerm**
5. Expand that app and turn **Google Chrome** **on**.
6. If Chrome is not listed, I will trigger the prompt again; then it appears.
7. Quit and reopen Chrome if the toggle was already off then on.
8. Reply: **Chrome access granted**.

Direct link (paste in Terminal or Safari):

```
x-apple.systempreferences:com.apple.preference.security?Privacy_Automation
```

## I still cannot control Chrome after that

Export from CPIS instead and drop CSV/XLSX in `data/imports/cpis/`.
See `docs/CPIS_EXPORT.md`.
