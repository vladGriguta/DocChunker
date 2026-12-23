# Benchmarks

Run on 23 December 2026 with DocChunker 0.4.0 and 0.5.0, Docling 2.159.2, Unstructured 0.27.40, MarkItDown 0.1.10, langchain-text-splitters 1.2.0 with docx2txt 0.10, and LibreOffice 24.2 as the reference. Every tool was used the way its documentation suggests, with chunks of at most 1,000 characters.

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

## Repeat them

The commands are at the top of each script. Each tool needs its own virtual environment, because their dependencies conflict.
