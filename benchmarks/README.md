# Benchmarks

Run on 23 and 24 December 2026 with DocChunker 0.4.0 and 0.5.0, Docling 2.159.2, Unstructured 0.27.40, MarkItDown 0.1.10, langchain-text-splitters 1.2.0 with docx2txt 0.10 and pypdf 7.4.2, Chonkie 1.7.0 with the same two readers, and LibreOffice 24.2 as the reference. Every tool was used the way its documentation suggests, with chunks of at most 1,000 characters. These were the newest releases on PyPI on 24 December 2026.

## 1. Twelve facts in one contract

`contract.py` builds a services agreement the way law firms do in Word. For each of twelve things someone could ask, it checks whether the needed words stand together in one chunk.

| | DocChunker 0.4.0 | Docling | Unstructured | MarkItDown | LangChain | DocChunker 0.5.0 |
|---|---|---|---|---|---|---|
| Clause number next to its text (6.3) | - | yes | yes | - | - | yes |
| Section title next to its text | yes | yes | yes | yes | yes | yes |
| Exclusion next to every item of its list | - | yes | yes | yes | yes | yes |
| Same, for a clause that had to be cut | - | yes | yes | yes | - | yes |
| Table row with its column names | yes | yes | - | - | - | yes |
| Filled-in template field | - | yes | yes | yes | yes | yes |
| New value of a tracked change | - | yes | yes | yes | yes | yes |
| Old value of a tracked change is gone | yes | yes | yes | yes | yes | yes |
| Footnote next to the sentence it limits | - | - | - | - | - | yes |
| Text box | - | yes | yes | yes | yes | yes |
| Table inside a table cell | - | yes | yes | yes | yes | yes |
| Title with nothing under it | yes | - | yes | yes | yes | yes |
| **Total** | **4** | **10** | **10** | **9** | **8** | **12** |

Chonkie, added later, gives the same answers as LangChain in every line. Saved as PDF with the changes accepted, the contract is easier, because numbers and footnotes are then ordinary text: DocChunker keeps 12, LangChain and MarkItDown 11, Docling, Unstructured and Chonkie 10.

This is one document, and its facts were chosen by the author of DocChunker because they matter in contracts. It shows what to check in your own tool. It is not a general ranking.

## 2. Visible words that reach the chunks

`public_files.py` takes the Word files that Apache POI and LibreOffice collect for their own tests: 1,797 files, many of them deliberately odd. LibreOffice draws each one, and the words on the page are compared with the words in the chunks. 491 files have at least 20 words and are used for the score.

| | Not opened | Words kept | Files losing more than 10% | Largest chunk |
|---|---|---|---|---|
| DocChunker 0.4.0 | 10 | 94.3% | 35.6% | 103,686 |
| Docling | 2 | 97.3% | 24.2% | 1,000 |
| MarkItDown | 5 | 97.8% | 17.1% | 1,000 |
| Unstructured | 4 | 97.6% | 17.9% | 1,000 |
| LangChain | 0 | 97.7% | 17.9% | 1,000 |
| DocChunker 0.5.0 | 0 | 99.0% | 10.8% | 1,000 |

- "Words kept" counts only the files that a tool opened. A file it could not open counts as losing everything in the third column.
- Page headers, footers, tables of contents, charts, diagrams and deleted text are removed from the reference, so that no tool wins or loses by them.
- **Home advantage:** these files were also used to find two of the bugs fixed in 0.5.0.
- They are test files of office software, not typical office documents. On ordinary files the differences are probably smaller.
- LibreOffice is a good reference, not a perfect one.

## 3. Search in Romanian

`romanian_search.py` measures how often BM25 finds the right paragraph for 1,190 questions about 240 paragraphs ([XQuAD-ro](https://github.com/google-deepmind/xquad), CC BY-SA 4.0). In brackets: among the first three.

| | Typed properly | Without diacritics |
|---|---|---|
| Letters a to z only (DocChunker 0.4.0) | 87.6% (94.6%) | 78.2% (87.9%) |
| Words as typed | 85.7% (93.4%) | 75.9% (86.6%) |
| Without diacritics (default in 0.5.0) | 86.3% (94.0%) | 86.3% (94.0%) |
| With word endings removed | 92.6% (98.0%) | 92.6% (98.0%) |

The first line shows why the old behaviour went unnoticed: cutting words at every diacritic works like a crude way of removing endings, so questions typed properly did well. The loss only appears when people type the way they usually do on a phone.

This is keyword search over 240 paragraphs. Search with embeddings was not measured.

## 4. Cells of long tables

`tables.py` puts 155 Wikipedia tables ([WikiTableQuestions](https://github.com/ppasupat/WikiTableQuestions), CC BY-SA 4.0), all longer than one chunk, in Word files, and 50 of them also in PDF. A cell is readable when one chunk holds its value, its column name and the first cell of its row.

| | Word: readable | Word: whole tables | PDF: readable | PDF: whole tables |
|---|---|---|---|---|
| DocChunker 0.5.0 | 100.0% | 155 of 155 | 99.4% | 37 of 50 |
| Docling 2.159 | 99.1% | 23 of 155 | 98.2% | 4 of 50 |
| Chonkie 1.7.0 | 18.7% | 0 of 155 | 57.8% | 0 of 50 |
| LangChain | 21.6% | 0 of 155 | 54.4% | 0 of 50 |
| MarkItDown | 18.8% | 0 of 155 | 33.5% | 0 of 50 |
| Unstructured 0.27.40 | 23.9% | 0 of 155 | 32.7% | 0 of 50 |

- These are all the tables in the collection that have 2,000 to 20,000 characters, 3 to 8 columns, and distinct names in the first row and first column. None was used to find bugs in DocChunker.
- The first row is marked as header in Word. Without the mark DocChunker kept 99.6% in Word, because it did not repeat the header of one table.
- The PDF repeats the header on every page, which helps the splitters that do not know what a table is.

Run again on 29 December 2026 with DocChunker 0.7.1 and langchain-text-splitters 1.2.0: the same 100.0% and 21.6% of 44,183 cells in Word. Every value was in some chunk in both, so what is lost is the name of the column or of the row. Larger chunks help the plain splitter and overlap hardly does:

| Chunk size, overlap | 1,000, 0 | 1,000, 200 | 2,000, 200 | 4,000, 400 |
|---|---|---|---|---|
| Readable, plain text and recursive splitter | 21.6% | 21.8% | 42.1% | 70.4% |

To get this figure for a Word file of yours and the chunks of any tool, run `table_check.py`.

## 5. A merged first column

`merged_table.py` builds a price list where the region is written once, in a cell merged over its eight rows, and counts the prices that stand in one chunk with their region and column names, out of 32.

| Chunk size | LangChain with docx2txt | DocChunker |
|---|---|---|
| 200 | 5 | 32 |
| 400 | 13 | 32 |
| 800 | 30 | 32 |
| 1,000 | 32 | 32 |

The whole table is about 1,000 characters long, which is why the difference disappears at that size.

DocChunker 0.5.3 was run here, and it gives the same figures as 0.5.0 in sections 1 and 4. For section 2, both versions were run on a newer and larger copy of the files (624 with at least 20 words): each keeps 98.7% of the words and loses more than 10% in 12.3% of the files, against 97.5% and 19.4% for LangChain.

## 6. The backtest: invoices, reports and other PDFs

`backtest.py` runs over 513 openly licensed PDFs with 10,636 known answers, on your own machine. It is the test that every PDF rule has to pass: a rule stays only when it helps documents from more than one source.

Run on 25 December 2026 (DocChunker 0.6.0 on 27 December) with DocChunker 0.5.6 and 0.6.0, Docling 2.159.2 (without OCR, as scans are left out) and LangChain. "Together" means that a value stands in one record with what names its row. "Named" means that the record also has the name of its column. Each document weighs the same.

| | | DocChunker 0.5.6 | DocChunker 0.6.0 | Docling | LangChain |
|---|---|---|---|---|---|
| Invoices (ZUGFeRD corpus, 111 files) | together | 78.8% | 95.3% | 71.5% | 31.3% |
| | named | 37.4% | 88.2% | 63.1% | 0% |
| | blind, together | 79.5% | 89.8% | 57.8% | 20.2% |
| | blind, named | 17.6% | 56.9% | 54.0% | 0% |
| Government reports (ICDAR 2013, 65 files) | together | 90.9% | 95.4% | 82.6% | 86.2% |
| | named | 66.0% | 74.7% | 76.2% | 0% |
| | blind, together | 83.2% | 87.3% | 82.0% | 84.0% |
| | blind, named | 80.1% | 78.6% | 78.3% | 0% |
| Tables from the web (olmOCR-bench, 160 files) | together | 76.5% | 80.5% | 71.9% | 84.4% |
| | named | 50.3% | 58.5% | 48.0% | 0% |
| | blind, together | 79.6% | 86.2% | 58.5% | 82.5% |
| | blind, named | 47.6% | 49.4% | 36.9% | 0% |
| Reading order in columns (olmOCR-bench, 177 files) | in order | 80.9% | 85.1% | 90.1% | 90.4% |
| | blind, in order | 85.0% | 85.0% | 93.5% | 95.3% |

- "Blind" is about a third of the documents. Their failures are never shown, so no rule was written for them, but their totals are seen after every change. The other lines are the documents that the versions since 0.5.7 were improved on, which is a home advantage over the other tools.
- LangChain keeps lines of text as they are. A row that fits on one line stays together, but column names are not repeated, so "named" is 0% by design.
- DocChunker is behind in reading order on pages with several columns, mostly patents and magazines.
- The invoices come from few programs, so many of them look alike.

## Repeat them

The commands are at the top of each script. Each tool needs its own virtual environment, because their dependencies conflict.
