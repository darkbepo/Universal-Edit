# 03: Danish locale

Status: done
Blocked by: None
Milestone: M8
Goals: G3, G4

- [x] RAR listings show May / October dates (bsdtar LC_TIME=C).
- [x] LibreOffice CSV import / export read numbers the same in every locale.
  Import: language token 1033. Export: numbers at full precision, not "as shown"; LibreOffice
  still writes its own locale's decimal sign (token 6 doesn't change that, checked with 24.2):
  only running soffice with `LC_CTYPE=C.UTF-8` (no LC_ALL) does — left for `tools/libreoffice.py`.
- [x] Number boxes accept '.' as the decimal sign; the document editor's code font has Linux fallbacks; the data editor sorts decimal-comma numbers in ';' files.
