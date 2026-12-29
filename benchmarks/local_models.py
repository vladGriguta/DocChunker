"""Do small local models cite the right clause of a Word contract?

The same model gets the same question twice: once with chunks made the usual way
(pandoc to Markdown, then a splitter at 1,000 characters with 200 of overlap) and
once with DocChunker's chunks. Both times it sees the four chunks that BM25 ranks
first. Only the clause number is scored.

    pip install docchunker llama-cpp-python langchain-text-splitters rank-bm25
    python benchmarks/local_models.py model.gguf examples/contract.docx
    python benchmarks/local_models.py model.gguf cloud-service-agreement.docx

pandoc has to be installed. The second contract is Common Paper's Cloud Service
Agreement, and its questions are used for any file name that has "cloud" in it.
"""

import re
import subprocess
import sys
from pathlib import Path

from langchain_text_splitters import RecursiveCharacterTextSplitter
from llama_cpp import Llama
from rank_bm25 import BM25Okapi

QUESTIONS = {
    "contract": [
        ("How can we, the customer, end this contract for any reason, and with how much notice?", "6.3"),
        ("When do we have to pay the invoices?", "3.1"),
        ("What is the supplier not liable for?", "5.2"),
        ("What interest do we owe if we pay an invoice late?", "3.2"),
        ("What happens to our data when the agreement ends?", "6.4"),
        ("Can we end the agreement at once if the supplier seriously breaks it?", "6.2"),
    ],
    "cloud": [
        ("Can the provider use our name and logo in its marketing?", "12.8"),
        ("Can the provider train AI models on our data?", "1.6"),
        ("What do we get if the provider breaks its warranty?", "6.4"),
        ("Do the warranties cover beta products?", "12.7"),
        ("Can we export the product outside the United States?", "12.13"),
    ],
}

PROMPT = """Text from a Word contract:

{text}

Question: {question}
Answer in one or two sentences and cite the clause number exactly, so I can quote it in an email. \
End with a line 'Clause: <number>'."""


def output_of(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout


def usual_chunks(path: str) -> list[str]:
    text = output_of("pandoc", path, "-t", "markdown", "--wrap=none")
    return RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200).split_text(text)


def docchunker_chunks(path: str) -> list[str]:
    return re.split(r"===== \d+ of \d+ =====\n", output_of("docchunker", path))[1:]


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def best(chunks: list[str], question: str, count: int = 4) -> str:
    scores = BM25Okapi([words(chunk) for chunk in chunks]).get_scores(words(question))
    ranked = sorted(range(len(chunks)), key=lambda i: -scores[i])[:count]
    return "\n\n-----\n\n".join(chunks[i] for i in sorted(ranked))


def clause(answer: str) -> str:
    """The number on the last 'Clause:' line, or the line itself when it has none."""
    lines = re.findall(r"Clause:\W*(.*)", answer) or [answer[-60:]]
    number = re.match(r"\d+(?:\.\d+)*", lines[-1])
    return number.group() if number else lines[-1]


def main(model: str, path: str) -> None:
    llm = Llama(model, n_ctx=8192, seed=1, verbose=False)
    questions = QUESTIONS["cloud" if "cloud" in Path(path).name else "contract"]
    for name, chunks in (("usual", usual_chunks(path)), ("DocChunker", docchunker_chunks(path))):
        right = 0
        for question, expected in questions:
            prompt = PROMPT.format(text=best(chunks, question), question=question)
            reply = llm.create_chat_completion([{"role": "user", "content": prompt}], temperature=0, max_tokens=1500)
            cited = clause(reply["choices"][0]["message"]["content"].split("</think>")[-1])
            right += cited == expected
            print(f"{name}: expected {expected}, cited {cited} | {question}", flush=True)
        print(f"{name}: {right} of {len(questions)} right", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
