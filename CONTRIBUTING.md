# Contributing

The most useful thing you can send is a document that comes out wrong. A small example is enough, and code is welcome but not expected.

## Report a file that comes out wrong

```bash
uvx docchunker your-file.docx
```

This prints the chunks on your computer and uploads nothing. If one of them is wrong, [open an issue](https://github.com/vladGriguta/DocChunker/issues/new?template=wrong-chunk.yml) with the chunk and what you expected.

Issues are public, so please don't attach confidential files. Copy the part that goes wrong into a new document, replace the names and the amounts, and check that it still goes wrong.

## Known gaps

These are open to anyone. If you start on one, say so in an issue, so that two people don't do the same work.

- **Comments in Word files** are left out without a message. They could go next to the sentence they belong to, or at least give a warning.
- **A group name typed once** in the first column of a table, with empty cells below it, is not repeated on the rows it covers. Merged cells already work.
- **Forms with two columns and no colons** after the labels are read as a table with column names, so the first row gets repeated in the others.
- **PDF pages with several columns** lose the reading order more often than I would like.
- **Hebrew and Arabic tables in PDF** keep their columns from left to right.

## Change the code

```bash
git clone https://github.com/vladGriguta/DocChunker
cd DocChunker
pip install -e ".[dev]"
pytest
```

- Add a test that fails without your change. Use an invented document, never a real one with personal data.
- Prefer a rule that follows from how the file format works over one that fits a single file.
- If chunks of existing files change, say which and why in the pull request, since people have to rebuild their index.
- Add a line to `CHANGELOG.md`.
