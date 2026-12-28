## What is new in 0.3.0

- **More kinds of files.** Excel (`.xlsx`, `.xlsm`, and the old `.xls`) and SPSS (`.sav`, `.zsav`) are read directly, besides CSV, TSV, JSON, JSON Lines and SQL dumps. Macros are never run.
- **A simple page.** Three steps: choose the file, say what is in it, press *Check my file*. Everything else is one click away under *All options*.
- **The rules of the columns are suggested for you.** datapipe reads a new kind of file, proposes what each column holds, and you correct and confirm it in a table.
- **Tables after a check.** Counts and percentages, averages and medians, cross-tables with a chi-square test, comparison of groups, month by month, correlation, with weights if the data has them. A list of hints says what can be done with your file.
- **Results to take away.** One Excel file with everything, an SPSS file, or a PowerPoint presentation with real tables and charts, in your own design if you have one. Neither SPSS nor PowerPoint is needed.
- **Empty Excel forms** to hand out when other people fill in the data, with the hints and lists of your rules.
- **Strict checking explained.** Every stop says why. Under the strict level a result has to be looked at and confirmed; the person who ran the file may do it, and the log says so.
- **Safer with damaged or hostile files:** limits on size, memory and time for every format, and one unreadable value costs one row, not the whole file.
- Guides in [English](https://github.com/Aleks108-heaven/datapipe-prototype/blob/main/docs/GUIDE_EN.md) and [Ukrainian](https://github.com/Aleks108-heaven/datapipe-prototype/blob/main/docs/GUIDE_UK.md). The page itself speaks both.

Upgrading: install over the old version. Your files, results, rules and settings stay as they are.

## Which file do I download?

| You have | Download | Then |
| --- | --- | --- |
| **Windows 10 / 11** | `datapipe-windows-setup.exe` | Double-click it and approve the administrator prompt. It installs for everyone on the computer, into `Program Files`, where Windows protects it from being changed by programs that run without administrator rights. Start it from the Start menu. |
| Windows, no administrator rights | `datapipe-windows-setup.exe` | Run it from a terminal as `datapipe-windows-setup.exe /CURRENTUSER`: it installs for you only. Or use `datapipe-windows.exe`, one file, nothing installed. |
| **Mac with an Apple chip** (M1, M2, M3 ...) | `datapipe-macos-arm64.dmg` | Open it, drag `datapipe` to Applications. The first time, macOS asks before opening it: see the note inside the disk image. |
| **Mac with an Intel chip** | `datapipe-macos-x86_64.dmg` | The same. ( > About This Mac tells you which chip you have.) |
| Linux | `datapipe-linux-x86_64.tar.gz` | `tar xzf datapipe-linux-x86_64.tar.gz && ./datapipe` |

datapipe opens in your web browser and keeps everything on your computer: nothing is sent anywhere. Your data files go in `datapipe/files` in your home folder, the results are written to `datapipe/work`.

## Is it safe? What to expect

- **These files are not code-signed.** A signature needs a certificate that somebody pays for (Windows) or an Apple Developer ID (macOS). So Windows says "Unknown publisher" and macOS says it cannot check the app for malware. The source code is public in this repository and every file here is built from it by GitHub's own build, which you can read under *Actions*.
- **Check your download** against `SHA256SUMS.txt` (Windows: `Get-FileHash <file>`, Mac/Linux: `shasum -a 256 <file>`). The numbers must be identical.
- Windows Security (Smart App Control, SmartScreen) may still refuse an unsigned program on a computer where it is strict. That is the missing signature, not something wrong with the file.

Full instructions: <https://github.com/Aleks108-heaven/datapipe-prototype/blob/main/docs/INSTALL.md>
