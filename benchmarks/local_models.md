# Local models with and without DocChunker

Large models in an assistant can go back to a Word file when its text looks wrong ([that comparison](claude.md)). A model that runs on your own machine usually answers from the few chunks it is handed. On 29 December 2026, [local_models.py](local_models.py) gave the same questions to two models small enough for a laptop, with two kinds of chunks:

- **Usual:** pandoc to Markdown, then a splitter at 1,000 characters with 200 of overlap.
- **DocChunker 0.7.1:** its own chunks, with the default settings.

Both ways the model saw the four chunks that BM25 ranks first for the question.

| Answers that cite the right clause | Usual | DocChunker |
|---|---|---|
| Gemma 4 E4B (Q4_K_M), [our test contract](../examples/contract.docx) | 0 of 6 | 6 of 6 |
| Gemma 4 E4B, Common Paper Cloud Service Agreement | 0 of 5 | 5 of 5 |
| Qwen 3.5 9B (Q4_K_M), our test contract | 0 of 6 | 6 of 6 |
| Qwen 3.5 9B, Common Paper Cloud Service Agreement | 0 of 5 | 5 of 5 |
| **Total** | **0 of 22** | **22 of 22** |

## What to make of it

- Only the clause number is scored. The answers themselves were right in 20 of 22 cases with the usual chunks, which is what makes a wrong number easy to miss. In the other two, both models gave only the exception for December and not the 45 days for paying an invoice, because the chunk with the rule was not retrieved.
- The usual chunks do not contain the right numbers, so a larger model given only those chunks could not cite them either. Word counts clause numbers when it draws the page, and pandoc counts them differently or leaves them out.
- On the test contract both models cited a number that was wrong (11 for clause 6.3). On the Common Paper one Gemma gave the title of the clause, which is a fair fallback, and Qwen mostly gave a wrong number.
- These are 11 questions about clauses on two contracts, one of them written by the author of DocChunker. They say nothing about questions that need no clause number.
- Temperature 0, one run for each question.

The story with the chunks side by side: [docchunker.com/docs/small-local-models-rag](https://docchunker.com/docs/small-local-models-rag).
