# JARVIS File & Folder Management

The local-first file manager is available through FeatureHub `fm` commands. It uses Python's standard library and does not upload file contents.

## Commands

- `fm dirs` — common Home, Desktop, Downloads, Documents, Pictures, Music, Videos and Temp paths.
- `fm list "<folder>"` — list a directory (up to 500 entries).
- `fm search "<root>" :: <glob-or-name>` — bounded filename search, e.g. `fm search "C:\\Users\\Rolex\\Downloads" :: *.pdf`.
- `fm search "<root>" :: content:<text>` — case-insensitive search in eligible text files; files over 1 MB and common binary formats are skipped.
- `fm create file "<path>"` / `fm create folder "<path>"`.
- `fm rename "<source>" :: "<destination>"` and `fm move ...` show a transfer preview; run `fm transfer confirm` to apply it. `fm copy ...` copies immediately. Existing destinations are never overwritten.
- `fm delete "<path>"` — preview and store a pending deletion, then run the exact `fm delete confirm "<path>"` shown. Drive roots, home, and current working directory are protected.
- `fm organize "<folder>" :: type|date|size` — preview moves into extension, modified-month, or size buckets. Run `fm organize confirm` to apply.
- `fm bulk-copy "<source glob>" :: "<existing destination folder>"` — copies matching files from one parent directory, up to 500; existing names are skipped.
- `fm zip "<file-or-folder>" :: "<new archive.zip>"`.
- `fm unzip "<archive.zip>" :: "<new-or-empty destination>"` — blocks ZIP path traversal and caps extraction at 10,000 entries / 2 GB expanded data.

## Safety and limits

Search skips hidden directories, symlinks, common build/cache folders and Windows system directories; it scans at most 2,500 files and returns at most 100 matches. This is bounded whole-root search, not Windows Search indexing or a full-text index. ZIP extraction validates member paths before extraction. Copy/move/rename refuse overwriting existing destinations. Delete, organize, move and rename require explicit follow-up confirmation. Confirmed moves and renames can be undone during the current JARVIS session.

## Drive browser and desktop commands

Open **File Manager** to browse drives and accessible folders. **Manage files** operates on the selected item. New files and folders are created in the directory being viewed. Relative paths in chat or speech also start in that directory. Use an absolute path or a Windows known folder such as Documents or Downloads when the drive list is open.

| Task | Example |
|---|---|
| List drives or browse one | `show my drives` or `open drive D` |
| Browse a directory | `open folder "D:\Work files"` |
| Select or open a file | `show file "D:\Work files\notes.txt"` or `open file "D:\Work files\notes.txt"` |
| Create an item | `create folder Projects in Documents` or `create file "notes.txt" in Downloads` |
| Copy or move to an existing folder | `copy file "D:\Work files\notes.txt" to Downloads` or `move folder "D:\Projects" to "E:\Archive"` |
| Rename in place | `rename file "D:\Work files\notes.txt" to "meeting.txt"` |
| Recycle | `recycle folder "D:\Drafts"` |

Quote paths that contain the words “to” or “in”. Copy and move use the Windows Shell and report the outcome in the File Manager and desktop log. Existing destination names are preserved. Recycling asks you to confirm the exact path. Access follows your Windows account and the selected drive's capabilities.
