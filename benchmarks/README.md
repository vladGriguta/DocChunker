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

## 7. Questions about contracts and financial reports

`retrieval.py` asks 2,301 questions about 404 public PDFs and checks whether a search brings back the whole answer. The answers were marked by the authors of the two datasets, not by us:

- **Contracts:** 150 contracts and 1,385 questions from [CUAD](https://huggingface.co/datasets/theatticusproject/cuad) (CC BY 4.0). The answer is a passage that lawyers marked.
- **Financial reports:** 254 documents of one or two pages and 916 questions from [TAT-DQA](https://huggingface.co/datasets/next-tat/TAT-DQA) (CC BY 4.0). The answer is a sentence, or a value with the names of its row and column.

"Whole" means that one chunk holds all of the answer. "Found" means that it is also whole in the best chunks that fit in 2,000 characters, the same amount of text for every tool. Each document weighs the same. Run on 31 December 2026, with the versions at the top of this page except Chonkie 2.0.0.

Keyword search (BM25):

| | Contracts: whole | found | Reports, tables: whole | found | Reports, text: whole | found |
|---|---|---|---|---|---|---|
| DocChunker 0.8.0, first run | 95.6% | 53.0% | 64.5% | 58.9% | 96.3% | 91.7% |
| DocChunker 0.8.1 | 95.6% | 53.0% | 87.3% | 77.9% | 96.3% | 91.7% |
| Docling | see below | | 98.1% | 81.6% | 98.8% | 94.2% |
| LangChain | 83.7% | 42.4% | 87.7% | 83.4% | 88.2% | 84.6% |
| LangChain, overlap of 200 | 91.3% | 45.4% | 94.4% | 90.1% | 95.5% | 90.7% |
| Chonkie | 82.6% | 41.9% | 88.4% | 84.2% | 88.0% | 84.5% |
| MarkItDown | 79.9% | 40.4% | 68.5% | 58.9% | 88.2% | 84.5% |
| Unstructured | 88.1% | 46.0% | 67.3% | 62.7% | 93.8% | 90.8% |

The blind third, 40 contracts and the reports with 291 questions. Embeddings are bge-small-en-v1.5:

| | Contracts: whole | found, keywords | found, embeddings | Reports: whole | found, keywords | found, embeddings |
|---|---|---|---|---|---|---|
| DocChunker 0.8.1 | 96.5% | 54.6% | 65.0% | 91.1% | 86.1% | 85.9% |
| Docling | 98.2% | 55.4% | 62.7% | 98.9% | 90.3% | 89.0% |
| LangChain, overlap of 200 | 91.5% | 47.7% | 52.9% | 94.2% | 89.4% | 84.8% |
| Unstructured | 86.4% | 47.0% | 49.6% | 81.1% | 77.7% | 76.4% |

- **Contracts** are where DocChunker does well, and nothing in it was changed for them. Docling is level with it there: the differences are within chance.
- **Financial reports** are where Docling does best. DocChunker lost the years above many tables. That was found with this test and fixed in 0.8.1, so its second line has a home advantage. On the blind third, whose failures were not looked at, whole answers went from 77.6% to 91.1%.
- "Whole" is kind to plain splitters on short pages. A chunk of 1,000 characters often holds a small table with its years at the top. Section 8 asks whether a model can then still tell which number belongs to which year: it mostly can.
- Docling reads pages with models and takes longer: 39.1 s for six of the reports on 4 cores, where DocChunker took 1.8 s and LangChain 0.5 s.
- Each question searches its own document only. Questions whose answer could not be placed with certainty were left out, 747 of 1,663 in the reports, and that favours simple tables. The rules are in `datasets/`.
- `retrieval.py score` prints 95% intervals for every difference, and the figures for 1,000 and 4,000 characters.

## 8. Do small models answer better from these chunks?

`answers.py` asks two local models for single numbers in the financial reports of section 7. They see the best chunks by keywords that fit in 2,000 characters. The questions and the scoring were fixed before any model ran. Run on 31 December 2026 with DocChunker 0.8.1.

| Right answers | Qwen 3.5 2B, 200 questions | Gemma 4 E4B, 88 questions |
|---|---|---|
| DocChunker | 85.5% | 87.5% |
| Docling | 90.0% | 93.2% |
| LangChain, overlap of 200 | 88.0% | 94.3% |
| Unstructured | 57.0% | not run |
| The value and its names were in one chunk shown | 93.6% | 96.7% |
| They were not | 30.9% | 36.4% |

- **What counts is that the value and its names arrive together.** The last two lines leave Unstructured out.
- **A label on every value made no clear difference here.** For the same question, a labelled value ("2019: 4,195") was right 1.4 points more often than one below its column name with Qwen (95% interval -2.5 to +5.0, without Unstructured) and 2.4 points less often with Gemma (-7.2 to +1.9). With Unstructured the figure for Qwen is +10.6 (+5.7 to +15.6), so that tool alone makes the difference.
- With Gemma, DocChunker is behind the plain splitter by more than chance (1.1 to 12.8 points).
- The documents have one or two pages, and most tables fit in one chunk with their column names. Longer tables, where a plain splitter leaves the names behind (section 4), were not tested with a model.
- 160 of the 200 questions are single cells out of calculations, asked with a fixed sentence. The run with Gemma was planned for 120 questions and stopped at its time limit.

### Contracts

[contracts.ipynb](contracts.ipynb) goes through this test step by step, with the results in it.

The same two models answered 195 questions about the contracts of section 7 that have a short answer written by a lawyer: whose law applies (129), how long one renewal lasts (42) and how much notice stops it (24).

| Right answers | Qwen 3.5 2B | Gemma 4 E4B |
|---|---|---|
| DocChunker | 56.9% | 61.5% |
| LangChain, overlap of 200 | 54.9% | 55.9% |
| Docling, 56 questions of the blind third | 58.9% | 58.9% |
| DocChunker, the same 56 | 58.9% | 60.7% |
| The marked clause was whole in one chunk shown | 93.9% | 97.8% |
| It was not | 15.8% | 16.7% |

- **Whether the clause arrives whole decides the answer**, much more than the model does. Without it the models mostly said that the text does not give the answer.
- DocChunker brought the whole clause for 112 of the 195 questions and the plain splitter for 89. In right answers the lead is smaller, 2.1 points with Qwen (95% interval -5.4 to +9.1) and 5.6 with Gemma (-1.5 to +12.6), so it may be chance. A short answer can often be read from half a clause.
- **The same question both ways:** for 53 questions only one of DocChunker and the plain splitter brought the whole clause. Qwen was right 47 times with it and 11 times without, Gemma 53 and 14 times.
- **Most clauses are lost in the search, not in the splitting.** With the plain splitter 174 of the 195 clauses are whole in some chunk, and the search brings 89 in 2,000 characters, 120 in 4,000 and 139 in 8,000. With DocChunker it is 188, then 112, 131 and 156. The models only saw the 2,000.
- Without the whole clause Qwen gave a wrong answer in 15.3% of cases and Gemma in 6.5%. The larger model says more often that the text does not give it.
- The first run with Qwen had examples such as "2 years" in the prompt, and the model copied them. They were removed, and the 66 questions about time were asked again.

## Repeat them

The commands are at the top of each script. Each tool needs its own virtual environment, because their dependencies conflict.
