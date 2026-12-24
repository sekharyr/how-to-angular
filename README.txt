Directory Playback | Python 3.9+ with Tkinter
Double-click Start Mac.command or Start Windows.bat and select a folder.
Alternatively: python3 viewer.py "/path/to/folder"
After scanning, the actual inventory JSON opens full screen on page 1, paused. Click Play to read it. After its final page the viewer resumes the project at the saved position or the first file. Inventory pages do not count toward segment sizes. Closing during the inventory preserves your saved project position. Select 0.5, 1 or a slower interval in the bottom bar.
Space pauses or resumes while the text has focus. Click Play/Pause at any time.
Esc shows the sidebar. F11 toggles fullscreen. Filter paths there to narrow the list.
Use Alt+Up/Down to change files. Left/Right scroll a page. Long lines wrap.
Restart plays from the beginning of the current list. Playback stops at the end.
Close normally to remember the file and approximate line under ~/.directory_playback.
Includes hidden files. Links and special files are skipped. Binary files and unsupported encodings are skipped.
Pages load incrementally without large-file prompts. Choose a folder
you are comfortable displaying. No recording or network access.
Pages hold up to 50 lines or 32,768 characters. + marks a continued line. Each page splits into screens that fit the window, including wrapped lines. Find searches the current screen. Saved positions reopen at the start of the page.
The upper left shows Page current/total for each file. An ellipsis appears while counting large files. Screen numbers track wrapped portions of that page.
Text automatically adjusts between 9 and 24 points, with up to 4 pixels of extra line spacing, to fit the whole page. If it still overflows, the viewer uses multiple screens at 12 points.

Before opening the first file, the viewer writes one recursive JSON inventory
under Inventories beside viewer.py. Keep this folder writable and outside
the directory you read. Playback stops if the inventory cannot be saved.
All regular files are hashed, including hidden files. Unsupported encodings
have null text counts. Links and special entries are recorded as skipped.
Keep inventories private because they contain relative paths and checksums.
Each run refreshes the same file after a successful scan. The filename suffix identifies the folder path.

Playback pauses near 1 MB (1,000,000 inventory bytes). It favors a folder
ending between 0.8 and 1.2 MB, otherwise the closest whole-file boundary
within the upper limit. Oversized files play to completion on their own.
Press Space or Continue to start the next file. Restart, manual file selection
and path filtering reset the grouping. Counts use original file sizes, including
files without a preview. No additional inventory files are created.
Only playable files count toward the pause interval. The inventory retains every regular file with a playable flag. Hidden text files, including .env, remain eligible.
