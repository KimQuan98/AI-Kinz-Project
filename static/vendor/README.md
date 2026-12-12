# Vendored front-end files

The sign-in, register and forgot-password pages load these files from the app
itself, not from a CDN (M8 S5, criterion A9: no requests to other hosts).

| Package | Version | Source | npm `dist.integrity` (checked) | Licence |
|---|---|---|---|---|
| bootstrap | 5.3.3 | `npm pack bootstrap@5.3.3` | `sha512-8HLCdWgyoMguSO9o+aH+iuZ+aht+mzW0u3HIMzVu7Srrpv7EBBxTnrFlSCskwdY1+EOFQSm7uMJhNQHkdPcmjg==` | MIT, `bootstrap-5.3.3/LICENSE` |
| bootstrap-icons | 1.11.3 | `npm pack bootstrap-icons@1.11.3` | `sha512-+3lpHrCw/it2/7lBL15VR0HEumaBss0+f/Lb6ZvHISn1mlK83jjFpooTLsMWbIjJMDjDjOExMsTxnXSIT4k4ww==` | MIT, `bootstrap-icons-1.11.3/LICENSE` |

Files are copied unchanged from the packages:

- `bootstrap-5.3.3/css/` and `bootstrap-5.3.3/js/` come from the package's `dist/css/` and `dist/js/`.
  The folder is not called `dist` because the repository ignores `dist/`.
- `bootstrap-icons-1.11.3/font/` comes from the package's `font/`.
- The two `.map` files are included so the browser's developer tools do not report a missing source map.

`SHA256SUMS` lists the SHA-256 of every file. The five files the pages load were
also compared with the bytes jsDelivr served for the same versions, and they are
identical. `tests/test_vendor_assets.py` checks the hashes and that the pages
fetch nothing from other hosts.

`.gitattributes` marks this folder `-text` so line endings are never changed.

To update a version, fetch the new package with `npm pack`, check its integrity
against `npm view <pkg>@<version> dist.integrity`, copy the same files, regenerate
`SHA256SUMS`, and update the expected hashes in the test.
