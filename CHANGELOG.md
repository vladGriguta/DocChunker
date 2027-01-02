# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.8.1] - 2027-01-02

Tables in financial reports read better. Rebuild the index for PDFs with such tables. Word files give the
same chunks as before.

### Fixed
- PDF tables without lines in which every second row is coloured, as in most annual reports filed in the
  US: each coloured row was read as a table of its own, without its column names.
- Column names that stand a little above a PDF table, such as "2019" and "2018" over the amounts, also
  when the title of the first rows or the sign of a currency stands in between.
- A first row of amounts is no longer taken for column names when only that row has a "$" or a dash:
  "FVPL: FVOCI | 10,875: 41,578" is now "FVOCI | 41,578".

### Added
- `benchmarks/retrieval.py`: 2,301 questions about 404 public PDFs (TAT-DQA and CUAD), to compare
  chunking tools by whether a search brings back the whole answer, and `benchmarks/answers.py`, which
  lets a local model answer from the chunks.

## [0.8.0] - 2026-12-30

Chunks are the same as in 0.7.1, so an index does not have to be rebuilt.

### Added
- An engine and a chunker for LightRAG, which finds them by itself when both packages are installed.

## [0.7.1] - 2026-12-29

Rebuild the index for Word contracts that have a cover page. Other files give the same chunks as before.

### Added
- The command line and the MCP server say which tracked changes in a Word file are still waiting for a
  decision, such as removed "30", added "45". The chunks show them as accepted, as before.
- A skill for Claude in `skills/docchunker`, and a [comparison](benchmarks/claude.md) of Claude with and
  without it.

### Fixed
- Clause numbers one too high ("9.4" for "8.4") in Word files where the section break before the first
  clause stands alone in a paragraph with a numbered heading style. Two of the Common Paper contract
  templates have this. On 224 public Word files, all 2,765 generated numbers that could be compared
  now agree with LibreOffice.

## [0.7.0] - 2026-12-29

Chunks are the same as in 0.6.0, so an index does not have to be rebuilt.

### Added
- An MCP server, so that Claude, Cursor, VS Code and other assistants can search and read Word and PDF
  files: `uvx "docchunker[mcp]" mcp`. The library itself needs nothing new.
- A command line: `docchunker contract.docx` prints the chunks, with `--json` their metadata too.

## [0.6.0] - 2026-12-27

This release adds a document loader for LangChain and reads patents, papers and some invoices better.
Chunks change in part of the files, mostly PDFs and a few Word files with a short line above the first
heading, so rebuild the index for those.

### Added
- `docchunker.langchain`: `DocChunkerLoader` and `DocChunkerParser`, a LangChain document loader and
  blob parser. Install with `pip install "docchunker[langchain]"`. The library itself needs nothing new.

### Changed
- A short header, footer or letterhead no longer makes a chunk of its own, such as "Marlow Supply, page 1
  of 2". It stands in the first chunk, under the first heading. The same goes for a short line above
  the first heading of a Word file, unless it is a sentence.

### Fixed
- PDF tables with a line of its own between the column names and the first row, such as the number of a
  contract: the column names were lost, and other text above the table was taken for them.
- Text below the last drawn line of a PDF table, such as the address in a footer, was read as a part of
  the last row.
- Patents: the numbers 5, 10, 15 beside every fifth line, mostly between two columns, stood in the middle
  of the sentences.
- PDF pages where a numbered list stands beside a column of text, such as the references of a paper, were
  taken for a table.

## [0.5.8] - 2026-12-25

This release is about tables in papers, reports and web pages saved as PDF. On the 56 web tables of
the backtest that no rule was written for, 86% of the values stand in one row with their name (0.5.7:
81%) and 49% also have their column name (42%).

### Fixed
- Numbers as papers write them, such as "<0.001", "4.79±0.37", "0.35**" and "(1.68, 4.72)", were taken
  for names, so rows of column names above them were read as data.
- PDF tables without lines where a group is named only on its first row: the rows of the group
  were put into one, or lost their column names.
- The footer of a page was read as a part of the last row of a PDF table that reaches down to it.

## [0.5.7] - 2026-12-25

This release is about invoices and other PDFs with tables. PDF chunks change in most files with
tables, so rebuild the index for those. Word files do not change.

### Added
- `benchmarks/backtest.py`: 513 openly licensed PDFs with 10,636 known answers, run on your own
  machine. It compares two versions, scores other tools, and shows what each PDF rule earns.

### Changed
- Tables without lines between their columns are now found by their column names, and the values
  are lined up below them. This one rule replaces several special ones. Items with descriptions over
  several lines, names over several lines and a first column without a name are read as rows. On the
  invoices of the backtest, 95% of the totals stand in one row with their item and 88% under
  their column name. In 0.5.6 it was 79% and 37%.
- Labels with a value beside them, such as "Invoice number" and "Payment due", are written
  "Invoice number: MF-20418", also when they stand to the right of an address.

### Fixed
- Tables with a line above and below only, as in many reports and papers: all rows were put into one.
- Items that go on on the next page without the column names keep their names.
- One name above three or more columns, such as "Total" above three grades, is given to each of them.
- Several invoices in one PDF: the numbers of all invoices but the first were dropped, because the
  line was taken for a page header with a page number.
- A bold "Total due 1,450.00" was taken for a heading.
- A letterhead beside a large title was mixed with it word by word.

### Removed
- The special handling of forms laid out as cards, added in 0.5.5. It served a single kind of document.

## [0.5.6] - 2026-12-24

PDF chunks change in many files with tables, charts, formulas or several columns of text, so
rebuild the index for those. Word files change only where a table has long column names above numbers.

### Fixed
- PDF pages with three columns of text, as in gazettes and newsletters, were read straight
  across when the lines of the columns stand at different heights, which mixed sentences.
- PDF paragraphs were cut into single lines when a page number or a running title stands
  further to the right than the text.
- PDF tables without lines where one name stands above two or more columns, such as "2010"
  above "Number" and "Percent": the values shared a cell, or the upper name was lost. Each
  value now has its own column and both names.
- Decimal numbers below each other in one cell were joined: "99.0" and "96.3" became
  "99.096.3".
- Text with wide spaces, formulas and the labels of a chart in PDFs were taken for tables of
  a single row. They are text again.
- PDF tables without lines where the rows stand close together, such as accounts: several
  amounts landed in one cell. Each line with amounts is now a row.
- A row of a PDF table cut by a page break is whole again when the column names are repeated
  on the new page.
- A title far below a table was taken for one of its rows, together with what follows it.
- Long column names above numbers were not used when the names of the rows were long too.
- Items of a numbered list with a coloured background were taken for tables.

## [0.5.5] - 2026-12-24

Only PDF chunks change, mostly in tables. Rebuild the index if you have PDF files with
tables. Chunks of Word files stay the same.

### Fixed
- PDF tables with coloured cells, as Word exports them: the colour behind each line of text
  was taken for a cell. Rows were split by line, and the names of the columns were repeated
  or sat above the wrong values.
- Forms laid out as cards, several on a row: each card is now one line with its labels and
  values. They were read across, so the values of different people were mixed.
- The last row of a PDF table without lines, cut by a page break with text in two or more
  columns, is whole again.
- PDF tables with lines only around the column names also keep their rows when descriptions
  take several lines or are wider than their column.
- Rows of a table at the top of a page that differ only in their numbers were dropped as
  repeated headers.

## [0.5.4] - 2026-12-24

Chunks change in many files, because very short ones are now joined with what stands next
to them. Rebuild your index.

### Changed
- A line under a table, or the last item of a long list, no longer makes a chunk of a few
  words. It joins its neighbour under the same heading when both fit in one chunk. A title
  goes with the table below it.
- Headers and footers that repeat on the pages of a PDF stand once, outside the sections,
  and not in the section where they happened to be on the first page.
- Hebrew and Arabic text in PDFs comes in the order it is read. It was backwards.

### Fixed
- PDF pages printed sideways, and column names written up the page, came out with their
  letters in reverse.
- PDF tables that lack some lines: without lines between the rows, all values of a column
  were one cell; without lines between the columns, a row was one text without column names;
  without lines on the left and right, the first or last column was missing.
- Names of rows that stand beside the borders of a PDF table, and totals set apart below it.
- Three and four rows of column names, and long column names above numbers.
- In PDF tables without lines, the rows of a group whose name is written once became one row.
- A table that holds only "No results" lost its column names.
- E-mail and web addresses in large or bold print were taken for headings.
- Rows of dots between a name and its value are left out.

## [0.5.3] - 2026-12-24

Chunks of some PDF files and of some tables in Word files change, so rebuild the index if
you have such tables.

### Added
- The name of a group in a row across the whole table ("Europe" above its rows) is repeated
  in every chunk that starts further down in the group.
- A group name written only on the first row of the group is added to the rows below it in
  brackets, as in "Region: (Europe)". Only when no other cell of the table is empty, since an
  empty cell can also mean that there is no value.

### Fixed
- Tables with two rows of column names that the file does not mark as such: "Price" above
  "Monthly" and "Annual" gave two columns called "Price". Now they are "Price Monthly" and
  "Price Annual".
- PDF tables without lines lost the column names after a page break inside a row, or when all
  column names were about equally long.
- A number broken over two lines in a narrow cell came out as "$278,00 0".
- Line numbers in the margin of contracts and court papers were mixed into the sentences.
- Highlighted words and frames around text in PDFs were read as tables.
- Short titles in the letters of the text, such as "Article 2", and clauses such as "IV.A.2."
  were glued to the paragraph above.

## [0.5.2] - 2026-12-24

Chunks of some PDF files change, so rebuild the index of your PDFs. Word files give the
same chunks as before.

### Fixed
- One of two narrow letters was dropped in small print: "skills" became "skil s" and
  "office" became "of ice".
- Tables with lines between the rows only, as in web pages printed to PDF: bank statements,
  invoices, reports. The row of column names was cut off from the rows, so an amount no
  longer said whether it was paid or received.
- Labels with their values beside an address or other text, such as "Currency" and "EUR",
  came out as all labels and then all values. Now each label stays with its value.
- A footer with two columns of different line spacing was read across both.
- In files that are mostly tables, ordinary text could be taken for headings.
- Phone numbers on their own line in a repeated footer were removed as page numbers.

## [0.5.1] - 2026-12-24

The chunks are the same as in 0.5.0.

### Fixed
- Reading PDFs from several threads could crash Python with a segmentation fault: pages were
  given back to PDFium outside the lock that protects it. All calls are now inside it.
- The same crash next to Docling, which also uses PDFium. When Docling is installed,
  DocChunker takes Docling's own lock, `docling.utils.locks.pypdfium2_lock`. If you hold that
  lock around DocChunker yourself, stop doing so with this version, or the call never returns.
  Any other code of yours that uses `pypdfium2` in threads should hold
  `docchunker.processors.pdf_second_reader.PDFIUM_LOCK`.

### Added
- Documentation, guides and the benchmark at [docchunker.com/docs](https://docchunker.com/docs).
- `benchmarks/tables.py`: 155 long Wikipedia tables in Word and PDF, and how many of their
  cells can still be read after chunking. Chonkie and PDF files in `benchmarks/tools.py`.
- `examples/word_numbering.py`: the numbers Word generates, with python-docx alone.

### Changed
- Description, keywords and links on PyPI. The links in the README work there too.

## [0.5.0] - 2026-12-24

A review of 0.4.0 with real Word and PDF files found 46 defects, 22 of them serious:
text, clause numbers and table values that were lost or wrong in ordinary files.
This release fixes them. One case is left: a two-column form without colons after its
labels is read as a table with column names. Chunks will differ from 0.4.0, so rebuild
your index.

### Fixed: installation
- `import docchunker` failed on Python 3.9 and 3.10, and with older PyMuPDF versions
  because PyYAML was not declared. Python 3.10 to 3.14 are now tested.
- `docchunker.__version__` said 0.1.4 in every release since.

### Fixed: Word files
- Lost without a word: tracked insertions, template fields (content controls), field
  results, text boxes, footnotes, tables inside tables, page headers and footers, and
  headings with nothing under them.
- Numbers that Word generates ("7.3", "Art. 12.", "(a)") are now in the text. Every
  second-level item used to be numbered "2.".
- `List Bullet 2` and similar styles, and bullets under a numbered step, keep their nesting.
- Headings are recognised from styles based on a heading style and from outline levels.
  A style called "Heading Chapter" no longer stops the program.
- Dates and amounts at the start of a paragraph are no longer taken for list items.
- Files with missing pictures, without a default style, in the "strict" format, and
  templates or files with macros (.dotx, .docm) can be read.

### Fixed: PDF files
- Text columns are read one after the other instead of line by line across the page.
- On the second page of a table, rows were labelled with the first row of that page
  instead of the column names. Empty merged cells took values from the row above.
- A bold word turned a whole line into a heading. Numbered titles were taken for list items.
- List numbers, and dates at the start of a line, were deleted.
- Running headers and footers no longer interrupt the text. Sentences and words cut by
  a line or page break are joined.
- Letters drawn with another font ("ț", "ș") stay in their word.
- CVs and similar pages: dates in front of job titles, and lines stretched to the right
  edge, are no longer taken for columns or tables. Two bold titles in a row stay apart, and
  an underlined title ranks above a plain one. List items that start in bold are not cut in
  two. "LLM-powered" keeps its hyphen when it breaks over two lines.
- A slanted watermark became the heading of the whole page. It is now kept once, on its own.
- Damaged files that other programs still open are repaired and read, with a warning.
- `Path` objects work.
- Reading is two to three times faster: a 352-page book takes 19 s instead of 64 s.

### Fixed: chunks
- `chunk_size` is a limit. Lists, table rows and cells of any length used to become one
  chunk, up to 100 times too large in public test files.
- Pieces of a long list, row or clause repeat their parent items, column names and the
  line that introduces them.
- Long paragraphs are not cut after "art.", "Abs." or "No.", nor inside a word.
- `has_overlap` is true only when something is repeated.
- Time grows with the length of the document: 4,000 paragraphs take 0.4 s instead of 15 s.
- One `DocChunker` can be used by several threads.

### Fixed: evaluation
- Words were cut at every letter outside a to z, so results for any language but English
  were wrong, and Cyrillic and Greek always scored zero.
- Expected text is found whatever its case, diacritics or line breaks.
- A single keyword written without brackets counted every chunk as a match.

### Added
- Tables without drawn lines in PDF files.
- A second PDF engine (PDFium) for pages where the first one misses text or fails.
- `page` in the metadata of PDF chunks.
- Warnings for scanned pages, damaged PDFs and text that cannot be decoded, and clear
  errors for passwords and empty files.
- `coverage` in evaluation reports: how often the answer is whole in some chunk.
- `stemming_tokenizer("ro")` and a `tokenizer` option for both retrievers.
- `document_id` for `process_document_bytes`.
- Benchmarks against Docling, Unstructured, MarkItDown and LangChain in `benchmarks/`.

### Changed
- **PDF files are read with pdfplumber instead of PyMuPDF.** PyMuPDF is under AGPL or a
  commercial licence, which many companies cannot accept inside a product. With its
  current version a plain install of DocChunker took 276 MB. Now it takes 70 MB, and
  everything in it is under a permissive licence.
- `compare_configs` gives every configuration the same amount of retrieved text
  (`context_chars`, default 4,000). Pass `k` for the old way, which favours large chunks.
- `process_documents` skips files it cannot read, with a warning, instead of stopping.
- `chunk_size` below 1, a negative overlap and a `min_chunk_size` above `chunk_size` are errors.
- Python 3.9 is no longer listed. It never worked and gets no security updates.

### Removed
- `examples/RAG_demo.ipynb`, which used parts of LangChain that no longer exist. See
  `examples/langchain_demo.py`.
- `requirements.txt`, which listed packages the library does not use.

## [0.4.0] - 2026-07-29

### Added
- **Rule-based heading inference for unstyled DOCX documents** (#9): documents
  written without Word heading styles now get a heading hierarchy inferred from
  formatting (bold, size, casing), so chunking preserves structure.
- **Improved rule-based PDF structure inference** (#10): geometric table
  detection via PyMuPDF keeps tables in reading order and out of the paragraph
  flow, document-wide font statistics normalize heading levels, and indentation
  tiers recover nested lists. Previously-xfailed PDF list/table structure tests
  now pass.

### Fixed
- Removed a leftover debug print in table row formatting (#8).

## [0.2.0] - 2024-08-27

### Added
- **PDF Support**: Full PDF document processing with intelligent structure detection
  - New `PdfParser` class for extracting text and detecting document structure from PDF files
  - Font-size based heading detection heuristics  
  - Indentation and bullet pattern list identification
  - Support for PDF processing through all existing methods (`process_document`, `process_document_bytes`, etc.)
  - PDF chunks maintain identical metadata structure to DOCX chunks

- **Element Overlap Functionality**: Configurable overlap between chunks for better context preservation
  - New `num_overlapping_elements` parameter in `DocChunker` constructor
  - Overlapping elements for list items and table rows to maintain context continuity
  - Overlap metadata tracking: `has_overlap` and `overlap_elements` fields in chunk metadata
  - Intelligent overlap management prevents infinite loops and excessive duplication

- **Enhanced Testing Infrastructure**:
  - YAML-driven test framework with source-specific expected failures (`xfail_pdf`, `xfail_docx`)
  - Comprehensive PDF test suite mirroring DOCX functionality
  - Overlap functionality tests covering basic usage, metadata tracking, and edge cases
  - Duck typing tests for flexible input handling (file paths vs BytesIO objects)

### Changed
- **Dependencies**: Moved `pypdf>=3.15.1` from dev dependencies to core dependencies
- **Documentation**: Updated README.md with PDF support examples and overlap parameter documentation
- **Version**: Bumped to 0.2.0 reflecting significant new functionality

### Technical Details
- PDF processing reuses existing `DocumentChunker` logic ensuring consistency across formats
- Overlap implementation maintains token counting accuracy and chunk size constraints  
- Source-specific xfail flags allow tracking format-specific capabilities and limitations
- All existing functionality remains unchanged - no breaking changes

### Testing
- 29 tests passing, 6 expected failures (xfail) for format-specific edge cases
- Full test coverage for new PDF and overlap functionality
- Backward compatibility validated for all existing DOCX processing workflows

## [0.1.4] - 2024-XX-XX

### Added
- Initial DOCX processing functionality
- Context-aware chunking with heading preservation
- Flexible input methods (file paths, bytes, BytesIO objects)
- Basic table and list processing
- RAG-optimized chunk generation

### Technical Implementation
- `DocxParser` for DOCX structure extraction
- `DocumentChunker` for intelligent chunking
- Token-based chunk sizing with tiktoken
- Hierarchical document structure preservation