<h1 align="center">QuickQuote</h1>

<p align="center">
  A desktop app that makes GST quotation PDFs. Save your clients and products once,<br>
  then pick them and click <em>Generate</em>. Your data stays on your computer.
</p>

> **Note:** This project was built mostly with AI and hasn't been independently reviewed. Check the prices and GST on a quotation before you send it.

<p align="center">
  <img width="800" alt="QuickQuote main window" src="https://github.com/user-attachments/assets/cd9c4312-b0c1-417d-bb37-fc01d27efab9" />
</p>

## What it does

- Works out CGST + SGST or IGST from the buyer's and seller's states.
- Handles several branches, each with its own GSTIN and address.
- Checks GSTINs, and fills in the city and state from a PIN code.
- Puts your logo, bank details and terms on the PDF.

It works offline, except that looking up a new PIN code sends it to the [India Post API](https://api.postalpincode.in).

## Download

Get it from the [latest release](https://github.com/Chetan-boi/QuickQuote/releases/latest) and unzip it into a folder you can write to, such as Documents. The apps aren't code-signed, so your system will warn you the first time:

- **Windows:** choose *More info*, then *Run anyway*.
- **macOS (Apple Silicon):** open Terminal in the unzipped folder and run `xattr -dr com.apple.quarantine QuickQuote.app` before opening it. Without this, the app can't save its files. On an Intel Mac, build it yourself.

Then open **Catalog & Settings** and add your company, a branch, bank details, clients and products.

## Run from source

You need Python 3.8 or newer with Tk 8.6 or newer.

```bash
git clone https://github.com/Chetan-boi/QuickQuote.git
cd QuickQuote
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python src/GUI.py
```

On Windows, use `python` instead of `python3`, and `.venv\Scripts\` instead of `.venv/bin/`.

## Blank window on macOS?

The Python that comes with macOS has an old Tk (8.5) that opens the window but draws nothing. Install a newer one from [python.org](https://www.python.org/downloads/) or with Homebrew:

```bash
brew install python-tk
```

Delete the `.venv` folder and follow the steps above again with the new Python. If a downloaded `QuickQuote.app` is blank, it's from before v1.0.2, so get the latest release.

## Build the app

```bash
.venv/bin/pip install pyinstaller
.venv/bin/python -m PyInstaller QuickQuote.spec
```

You'll find `QuickQuote.exe` or `QuickQuote.app` in `dist/`. Keep it in a folder you can write to, because it saves `quickquote.db` and your PDFs next to itself. Put your `resource` folder there too if you have one.

## Settings

Copy `resource/config.example.json` to `resource/config.json` and edit it to change the GST rate, quotation number, fonts or terms. The example file shows every option. For a logo, add `resource/logo.jpg`.

## License

[MIT](LICENSE)
