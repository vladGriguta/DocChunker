# Claude with and without DocChunker

Claude reads Word files on its own, so the question is what the [skill](../skills/docchunker) adds. On 29 December 2026 the same questions went to fresh Claude agents, half of them with the skill, and every clause number in the answers was compared with the document.

## The contract from this repository

[contract.docx](../examples/contract.docx), written by [contract.py](contract.py). The questions were how to leave the contract, when to pay and what the supplier is not liable for, with clause numbers. LibreOffice was not installed, as on most laptops.

| Model | Runs with wrong clause numbers, without DocChunker | With DocChunker |
|---|---|---|
| Haiku | 3 of 4 | 0 of 4 |
| Sonnet | 1 of 4 | 0 of 4 |
| Opus | 0 of 1 | 0 of 1 |

The wrong runs cited clause 11 for ending the contract (6.3 in Word) and clause 4 for payment (3.1), which is how pandoc numbers this file. In the right ones Claude noticed the problem and worked the numbers out from the XML of the file. In each column, one of the Sonnet runs and the Opus run had a longer list of questions, which included an invoice in PDF with 90 rows. All answers about the invoice were right with and without DocChunker.

## Public contract templates

Four templates from Common Paper (cloud service, software licence, pilot and partnership agreements), 11 runs without DocChunker and 9 with it on one or all of them. Every clause number was right in all of them, with and without. These contracts refer to their own clauses ("Section 6.3"), and Claude used that, or LibreOffice where it was installed, to check itself.

## What to make of it

- The gain is real with a small model and a contract that gives no hints. With a large model it is small.
- The contract with the wrong answers was made by the author of DocChunker, with the things that usually go wrong in it.
- The runs are few, so take the counts as an example and not as a rate.
- The comparison found two faults in DocChunker, both corrected in 0.7.1: clause numbers one too high in two of the templates, and no word about a tracked change that was still waiting for a decision. The runs with the first fault are not in the table, since it was found before them.

## The prompt

> We're the customer under two agreements in this folder. In contract.docx: how can we leave for any reason, when do we have to pay the invoices, and what is the supplier not liable for? In cloud-service-agreement.docx: can the provider use our logo in its marketing, can it train AI on our data, and what do we get if it breaks its warranty? Cite the clause number for each of the six answers so I can quote them in an email.

With the skill, the prompt starts with a request to use it. The Sonnet runs asked about one agreement at a time.

The same question with models that run on a laptop: [local_models.md](local_models.md).
