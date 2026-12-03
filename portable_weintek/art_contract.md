# Public Offline Artwork Tools
<!-- Source: pcyamzguy12138/weintek-hmi-mcp -->

Runtime dependency: Python 3.10+ standard library only. Distribute
`art_library.py`; optionally include `art_test.py` and this document. Do not ship
the user's or vendor's FLBX libraries. The caller provides local library paths.
No HTTP, network request, GUI, OCR, EasyBuilder installation or customer module
is needed. The module can be imported from this package or copied standalone.

## Server Contract

```python
from portable_weintek import art_library
result = art_library.query(args)
```

`args` is a JSON object. Required: `path` (one FLBX or an immediate-child folder).
Optional fields:

| Field | Meaning |
|---|---|
| `query` | Case-insensitive AND search, split on whitespace. Each matching source must itself match all words. Searches actual entry names, library filename and generic vendor-label translations. |
| `limit`, `offset` | Artwork pagination, defaults 30 and 0; maximum limit 100. |
| `width`, `height` | Exact source PNG pixel dimensions; all images in the entry must match. Not display scaling. |
| `states` | Exact state count. |
| `entry` | Exact entry name, returned `sources[].entryId`, or zero-based integer record index in a single file. |
| `state` | Zero-based state index to inspect. No meaning such as OFF/ON is inferred. |
| `output_png` | Export original bytes to a new PNG path; needs explicit `entry`, `state`, one artwork and one image in that state. Parent must exist. Never overwrites. |
| `runtime` | Optional CXOB; checks exact PNG bytes in its actual `project` or `mt8000/project` archive member. |

Same-name vendor records are legal, including different drawings with the same
state count. A name is not a unique selector. `entryId` is library SHA-256 plus
record index, separated by `:`. Identical ordered PNG sequences with the same
name are deduplicated; all matched source references are retained. Differently
named artworks are not merged, even when pixels happen to be identical. PNG
hashes are encoded-byte hashes, **not** decoded-pixel visual-equivalence hashes.
Record order, state order and multi-image states are preserved.

Results contain `libraries`, per-file `errors`, `partial`, `totals`, `items`,
`totalMatches`, `nextOffset`. `totals.entryRecords`, `stateRecords` and
`uniquePngImages` describe all successfully parsed libraries; `totalMatches`
describes deduplicated filtered artworks. `distinctNamedArtworks` is filtered.
Each item has `sources`, `imageSizes`, `stateCount`, `orderedImagesSha256`,
`states`, and a representative `preview`. Images include width, height, SHA-256,
PNG color type and optional `dataUri`. No preview URL requires a server.

`ok` means at least one library parsed and any requested runtime parsed. A mixed
folder can have `ok=true, partial=true`; always inspect `errors`. Unsupported or
damaged library files do not abort other libraries. An unsupported single file
returns `ok=false` and its error. Unrelated files/subdirectories are listed in
`skipped`; folders are not recursively searched. Missing input paths and invalid
arguments raise `OSError`/`ValueError`. Ambiguous export raises `ValueError` and
existing output raises `FileExistsError` before overwriting anything.

Supported format is structurally parsed FLBX v3, format 1, entry version 1, PNG
resource version 2. Every PNG chunk CRC, dimensions, deflate boundary, inflated
scanline length and row filter is checked. Duplicate labels are not errors.
Unknown resource formats, entry versions and nonempty unparsed tails fail that
library rather than being recovered by scanning PNG signatures.

Limits: 64 MiB/library, 512 MiB total source reads, 1,024 library files,
16 MiB inline PNG preview data per response, 64 MiB inflated scanlines per PNG.
Large query results keep metadata and report omitted data URIs explicitly;
select a smaller page or use exact export. No files are extracted from CXOB.

## Resolve And Preview

```python
selection = art_library.resolve({"path": library_path, "entry": entry_id})
html = art_library.preview_html(selection)
```

`resolve` requires one explicit, unambiguous artwork and returns
`schema="weintek-art-selection/1"` with the same source pins, ordered states,
all source PNG data URIs and hashes. It rejects `state`/`output_png`; use `query`
for one-state work. It fails rather than returning an incomplete image payload
when the inline budget is exceeded. `preview_html` produces a self-contained,
script-free all-state HTML string, revalidating PNG hashes and dimensions.
The caller decides whether and where to save it.

## Native Adapter Boundary

This module does **not** modify CMTP. `nativeHookup.supported=false` and
`objectBindingVerified=false` are deliberate. The currently public factory
profile has no qualified picture-reference record layout and readback contract.
Using a customer donor or arbitrary byte insertion would not establish binding.

A separate public native adapter can consume the resolved selection. Proposed
adapter API (not implemented here):

```python
adapter.bind_art(selection, *, source_cmtp, target, dest_cmtp) -> dict
# target explicitly identifies the window and native object.
```

The adapter must pin the source CMTP/profile and library versions, validate the
target object's class, register the ordered image resources, write its actual
picture references and state mapping, then independently decode/read back the
same destination CMTP. Its receipt should identify destination SHA-256,
window/object, selected entry/library hash, ordered state image hashes and
native references. Until that qualified writer exists, no native hookup is
advertised. No engine/server/release changes are made by this module.

Runtime `runtimeContainsPng`/`allSelectedPngsInRuntime` means only complete source
PNG bytes were found in the archive project member. It does not prove native
references, state selection, placement, screen visibility or device behavior.
Absence does not disprove a re-encoded or visually equivalent image.

## Local Tests

```text
python -X utf8 -m portable_weintek.art_test
python -X utf8 -m portable_weintek.art_library --args '{"path":"local-library.flbx","limit":5}'
```

Tests generate their own tiny libraries and runtime archives in temporary
directories: supported and mixed-folder queries, duplicate vendor names,
deduplication versus reversed states, dimensions/state filtering, pagination,
source-scoped search, exact PNG export/no overwrite, multi-image-state rejection,
inline preview/selection pins, CXOB presence without binding, malformed inputs,
and a standalone module copy without private dependencies. No actual libraries
are included; no GUI or simulation is started.
