# Phase 3 Report: File-in-Image Steganography

**Status:** Complete · 2026-12-07

## Implemented
- File payloads with sanitised filename, declared MIME (informational) and SHA-256 of the original.
- Content-based type identification (`forensics/filetype.py`): PDF, ZIP vs OOXML (by member names only,
  never extracted), images, audio, video, executables, text.
- Payload policy: size cap (16 MiB default) and category allow-list; **executables/scripts refused**.
- Streaming SHA-256/MD5 (`forensics/hashing.py`).
- Visual image-in-image bit-plane mode (`image/bitplane.py`) for demonstrations (FR-IMG-08); exact
  image-in-image is done by embedding the image file as a payload.

## Test results (all pass)
- PDF, ZIP, PNG, text and DOCX round-trip, both plaintext and encrypted, with hash verification.
- Extension spoofing (`holiday.jpg` that is a PDF) detected by content.
- ELF/PE/shebang payloads refused.
- Traversal filenames (`../../../etc/cron.d/evil`) sanitised on embed **and** on extract
  (a crafted container bypassing `from_file` is still sanitised when read).

## Security notes
Extracted files are returned as data only. The platform never executes, renders or unpacks them.
