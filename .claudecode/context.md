# DocChunker: context for coding assistants

Chunks DOCX and PDF files for search and RAG. Version 0.5.2.

## Rules that must not break

1. Nothing a reader can see is lost silently. Text that cannot be read (scans, damaged files) gives a warning or an error.
2. No chunk is larger than `chunk_size`, headings included. Sizes are in characters.
3. A chunk makes sense on its own: headings, column names, parent list items and the line that introduces a list or table are repeated when something is cut.
4. No invented content. Clause numbers are computed from Word's numbering rules, and a merged cell never takes a value from another cell.
5. Dependencies stay permissively licensed (no AGPL).
6. A `DocChunker` can be shared between threads: what is learned about one document lives in a copy of the parser.

## How it works

`DocChunker` picks a processor by format. The parser turns a file into elements (heading, paragraph, list_item, table), `hierarchy.py` nests them, and `document_chunker.py` turns the tree into chunks.

| File in `docchunker/processors/` | Job |
|---|---|
| `docx_package.py` | Opens the few parts of a Word file that hold text, tolerating broken ones |
| `docx_text.py` | What a reader sees in a paragraph: tracked changes, fields, notes, text boxes, styles, generated numbers |
| `docx_parser.py` | Word file to elements, headings guessed from formatting when there are no heading styles |
| `pdf_layout.py` | Characters on a page to lines, columns, paragraphs and tables without lines |
| `pdf_parser.py` | PDF to elements: headings, lists, tables over several pages, running headers |
| `tables.py` | Which rows are title, column names and data, for both formats |
| `hierarchy.py` | Nesting, for both formats |
| `document_chunker.py` | Tree to chunks |

`docchunker/evaluation/` measures retrieval: BM25 and keyword search, hit rate, MRR, coverage, comparison of settings within the same amount of text.

## Tests

- `pytest`. Word documents are built in memory, PDF fixtures come from LibreOffice (`data/unittests/generate_pdf_fixtures.py`).
- `data/unittests/*.yaml` describe expected chunks for a DOCX and its PDF.
- A new bug gets a test that fails first, built from the construct found in the real file.
- `benchmarks/` compares with other tools. Repeat it before changing any number in the README. The same numbers are on docchunker.com/benchmark, whose pages live in the docchunker-studio repository (`frontend/content`).
