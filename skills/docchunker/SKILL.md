---
name: docchunker
description: Use when reading, searching, comparing or quoting Word (.docx) or PDF files such as contracts, policies, invoices and statements, above all when clause numbers, table values or page numbers matter.
---
# Read Word and PDF files with DocChunker

Word generates clause numbers when it draws the page and does not store them in the text, so python-docx returns the clauses without them and pandoc can number them differently. DocChunker works the numbers out, shows tracked changes as accepted and tells you which are pending, puts footnotes beside their sentence and repeats the column names of long tables.

## Read a file

```bash
uvx docchunker "contract.docx" > /tmp/contract.txt
```

Without `uvx`: `pip install docchunker`, then `docchunker "contract.docx"`. It takes one file at a time.

The output is a series of passages, separated by lines such as `===== 12 of 71, page 4 =====`. `H1:` and `H2:` at the top of a passage are the headings it stands under, repeated in every passage of that section. Pages are given for PDF files only.

1. Convert every file the question is about, each to its own text file.
2. For a short document read all of it. For a long one search it with `grep -n`, then read the whole passage around each match.
3. Read the messages on the error output. They say which pages are scanned and missing, and which tracked changes nobody has accepted yet. Tell the user about both: a changed payment term may not have been agreed.

## Answer

- Quote clause numbers and page numbers exactly as printed in the passages. Do not count clauses yourself.
- In a table row such as `Item: A-12 | Net: 40.00`, the name before the colon is the column.
- If something is not in the text, say so, and mention pages that could not be read.
- Text in pictures and scans is not read. For those, look at the page itself or run OCR first.
