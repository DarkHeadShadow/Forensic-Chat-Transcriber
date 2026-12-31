# FCT – user guide (alpha)

[Magyar változat](USER_GUIDE.md)

FCT (Forensic Chat Transcriber) reconstructs the readable messages from a screen recording of a chat. For every message it shows the video frame the message came from. The program works on your own computer and does not send the recording anywhere.

> **Important.**
> - **Alpha version, for trying out. Not suitable for processing real case data:** its accuracy has only been measured on synthetic (artificially generated) samples.
> - FCT reconstructs the messages **visible** in the recording. It does not restore a messenger database and does not fill in missing content.
> - An export is **not automatically an authenticated record**. Recognition can be wrong, so compare every important message with its source image.

## Contents

1. [Installation](#1-installation)
2. [Making the recording](#2-making-the-recording)
3. [Quick start](#3-quick-start)
4. [Case, evidence, processing](#4-case-evidence-processing)
5. [Review and correction](#5-review-and-correction)
6. [Export and verification](#6-export-and-verification)
7. [AI suggestions (optional)](#7-ai-suggestions-optional)
8. [Troubleshooting](#8-troubleshooting)
9. [Privacy and uninstalling](#9-privacy-and-uninstalling)

## 1. Installation

### Requirements

| What you need | Notes |
| --- | --- |
| Windows 10 or 11, 64-bit | |
| [.NET 10 Desktop Runtime](https://dotnet.microsoft.com/download/dotnet/10.0) | for the graphical interface |
| [Tesseract OCR 5.5](https://github.com/UB-Mannheim/tesseract/wiki) | for text recognition; install to the default location |
| ffmpeg and ffprobe | for processing new videos; the installer can download them |

### Download

Get the latest release from the [Releases page](https://github.com/DarkHeadShadow/Forensic-Chat-Transcriber/releases). Choose one:

- `FCT-…-setup.exe` – installer (recommended);
- `FCT-….zip` – runs from an extracted folder, no installation.

You can check the downloaded file against `SHA256SUMS.txt` (PowerShell):

```powershell
Get-FileHash .\FCT-<version>-setup.exe -Algorithm SHA256
```

The value must match the corresponding line in `SHA256SUMS.txt`.

### Using the installer

1. Run `setup.exe`. No administrator rights are needed.
2. The installer is not digitally signed, so Windows may warn you. If the checksum matches: **More info → Run anyway**.
3. Accept the license, then tick the option to download ffmpeg and ffprobe (its label is in Hungarian: **ffmpeg és ffprobe letöltése**; about 115 MB, needs internet). It is off by default.
4. If a requirement is missing, the installer names it (in Hungarian).
5. Start it from **Start menu → FCT**.

### Using the ZIP

1. Extract the ZIP to a writable folder.
2. Put ffmpeg.exe and ffprobe.exe into `tools\ffmpeg` inside the extracted folder (or have them on PATH).
3. Run `FCT-check.cmd`. Every line must show `[OK]` (the messages are in Hungarian).
4. Start with `FCT.cmd`.

The self-check (`FCT-check.cmd`) is also present in the folder of the installed version.

**Switching to English:** the program starts in Hungarian. Open the **Nyelv** menu and choose **English**. The setting is remembered.

## 2. Making the recording

The quality of the result depends mostly on the recording.

**Supported:** the Android **portrait** view of Signal, WhatsApp and Viber. For Signal: light and dark theme, Hungarian or English interface. The WhatsApp and Viber profiles were calibrated on synthetic screens only, so check their results even more carefully.

**Not supported:** landscape, custom chat wallpaper, a photo or camera recording of the screen, iOS, other apps.

**Tips:**
- Use the phone's built-in screen recorder.
- Scroll slowly and steadily, in one direction. Scrolling too fast can leave gaps.
- Record one conversation per video.
- Do not trim or resize it, and do not send it through an app that recompresses video.
- Keep the original file unchanged.
- If the recording comes out black, the chat app's screen security setting may be blocking it.

Accepted files: MP4, MOV, MKV, PNG, JPG.

## 3. Quick start

The `samples` folder inside the program folder contains a synthetic demo video, so you can try the whole workflow safely.

1. **Case → New case…** – choose an empty folder.
2. **Add evidence…** – choose the video.
3. Select the evidence, choose the **signal-android** profile, then **Process**.
4. Step through the messages that need review (**Alt+↓**), correct them, then **Approve**.
5. In the **Export** box at the bottom left choose a format, then **Export**.

Use the **Theme** menu to switch between dark and light.

### The main window

| Area | Contents |
| --- | --- |
| left | evidence, processing, export |
| middle | **Exact frame** and **Video** tabs |
| right | filters, message list, editor, sources, history |

## 4. Case, evidence, processing

1. A **case** is a folder. Everything goes into it: the working copy of the evidence, frames, crops, database, log and exports. Open an existing case with **Case → Open case…**; on start the program reopens the last one.
2. When you **add evidence**, the original file is opened read-only. The program computes a SHA-256 hash and works on a copy.
3. **Before processing**, set:
   - **Profile:** the app shown in the recording (`signal-android`, `whatsapp-android`, `viber-android`). It is not detected automatically. The `generic` profile does not look for message bubbles, so it cannot produce a transcript.
   - **OCR languages:** default `hun,eng`.
4. Progress is shown in the status bar. **Cancel** stops the job; when you start it again, finished steps are not repeated.

## 5. Review and correction

Messages appear as bubbles, each with its status:

| Status | Meaning |
| --- | --- |
| ? unreviewed | the program flagged no uncertainty, but nobody has checked it |
| ! needs review | uncertain (e.g. only partly visible, low recognition confidence), or a saved correction not yet approved |
| ✔ verified / verified, corrected | approved, unchanged or with corrections |
| ✖ unreadable · ⊘ excluded | examiner's decision |

“Unreviewed” does not mean error-free.

**Filters:** status, direction, text (also without accents) and date (YYYY-MM-DD).

**Keys:**

| Key | Action |
| --- | --- |
| Alt+↓ / Alt+↑ | next / previous message to review |
| Alt+→ / Alt+← | next / previous frame |
| Ctrl+S | save |

### Viewing the source

When you select a message, the middle panel shows the **exact frame** with the source bubble highlighted.

- If there are several sources, pick one in the **Sources** list, then **Go to source**.
- On the **Video** tab the player jumps to the source time. This is only approximate; the evidence is always the exact frame.

### Correcting a message

1. **Raw OCR** is the recognised text. It cannot be edited and is kept.
2. Correct the text in **Working version**. **Sender**, **Direction** and **Displayed time** can also be corrected; what cannot be established stays “unknown”.
3. Enter a **Reason** (required), then **Save**.
4. After checking, **Approve**. Saving and approving are deliberately two separate steps.

### Other actions

| Action | Use |
| --- | --- |
| Exclude | false detection (not a chat message); not a deletion, can be reverted |
| Restore original | back to the program's original result |
| Merge | two adjacent messages (Ctrl+click), when one message was cut in two or appears twice |
| Split | when two messages were joined: mark the boundary in the working text with a line containing only `---` |
| ▲ Up / ▼ Down | fix the order |
| Add missing message | drag a rectangle over the bubble on the frame, type the text and direction, then **Add after selected** |
| Approve selected… | approves the selected messages after a preview |

Every change is listed under **History**: who changed what, when and why. The program asks before discarding unsaved changes.

## 6. Export and verification

1. Choose a **Format** (HTML, JSON, CSV, TXT) and a **Variant**:

   | Variant | Contents |
   | --- | --- |
   | working version | all messages with their status |
   | approved only | approved messages only; marked as partial |
   | raw OCR | the state before review |
   | comparison | the working version together with the raw values |

2. Press **Export** and give a file name. Existing files are never overwritten. The path of the finished file appears in the status bar.
3. A `.manifest.json` with the hashes and the change history are written next to the file.

**PARTIAL export** means not everything is included (for example the recording has an uncovered section, or you exported approved messages only).

The HTML export links to the source images and does not contain them. If the recipient needs the images, hand over the case folder structure as well.

Some labels and warnings inside exported files are in Hungarian.

**Verifying an export** (PowerShell, from the program folder; the installed version is in `%LOCALAPPDATA%\Programs\FCT` by default):

```powershell
$env:PYTHONPATH = "$PWD\engine;$PWD\site"
.\python\python.exe -m fct_engine verify-export --manifest "D:\case\exports\export.html.manifest.json"
```

## 7. AI suggestions (optional)

Off by default; enable it in the **AI** menu. The program is fully functional without AI.

It requires Ollama running on your computer with the MiniCPM-OCR model (`127.0.0.1:11434`). FCT downloads no models and connects only to the local machine.

- **Request suggestion:** the model reads the image crop of the selected message. The raw OCR and the working version do not change.
- **Accept:** only after comparing with the crop, with a reason. This is a save, not an approval.
- **Reject:** with a reason.

**Warning:** the model can be wrong and can invent text. It often gets the Hungarian letters ő/ű wrong. Take the red suspicion flags seriously, but a suggestion without flags can also be wrong. Details (in Hungarian): `AI.md`.

## 8. Troubleshooting

| Problem | What to do |
| --- | --- |
| The program does not start and asks for .NET | install the .NET 10 **Desktop** Runtime |
| ffprobe not found | run the installer again with the download option ticked, or copy ffmpeg.exe and ffprobe.exe into `tools\ffmpeg` |
| Tesseract not found | install it to the default location |
| Red bar: “The processing engine stopped” | **Restart engine**; if it happens again, run `FCT-check.cmd` |
| Processing is “partial” | the recording has an uncovered section (e.g. scrolling too fast); check it or record more slowly |
| Many “needs review” messages | poor image quality, wrong profile or unsupported screen |
| A message is missing or appears twice | compare with the frames; **Add missing message** or **Merge** |

Report problems on [GitHub Issues](https://github.com/DarkHeadShadow/Forensic-Chat-Transcriber/issues). **Do not attach real conversations, screenshots or case folders:** the page is public.

## 9. Privacy and uninstalling

- The program sends no data over the network. The installer downloads only if you ask it to.
- The **case folder** contains the whole recording and the messages, unencrypted. Handle it like the evidence itself.
- Settings (last case, language, theme) are stored in `%APPDATA%\FCT`.
- Uninstall through **Windows Settings → Apps**. Case folders remain; delete them separately if you no longer need them.

## License

The released package as a whole is distributed under GPL-3.0; FCT's own source code is Apache-2.0. Details in the program folder: `LICENSE-PACKAGE.txt`.
