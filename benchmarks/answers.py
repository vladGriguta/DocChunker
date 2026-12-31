"""Does a small local model answer better when a number is kept with its names?

    python benchmarks/answers.py ask model.gguf answers.jsonl docchunker.json docling.json
    python benchmarks/answers.py score answers.jsonl
    python benchmarks/answers.py ask model.gguf answers.jsonl docchunker.json --dataset contracts

Needs ``pip install docchunker llama-cpp-python pypdfium2``, the chunks from tools.py for
the files of ``retrieval.py list finance``, and a model of your own.

Each question asks for one number of a table in a financial report (TAT-DQA). The model
sees the best chunks by BM25 that fit in 2,000 characters, the same for every tool, and
may say that the number is not there. What it was shown falls in one of three groups:

    named    the number stands in a row with the name of the row, labelled with its column
    whole    a chunk holds the number and both names, but the number has no label
    missing  neither, although a model may still guess from what it sees

The questions are chosen before any model runs and without looking at the chunks: those
of the dataset that ask for one number, and single cells out of its calculations, asked
as "What is <row> for <column>?". At most three for each document.

With ``--dataset contracts`` it asks three things of the contracts in CUAD that have a short
answer written by a lawyer: whose law applies, for how long the contract is renewed, and how
much notice stops the renewal. Here "whole" means that a passage which the lawyers marked
stands in one chunk shown.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
from typing import Any

from backtest import records
from retrieval import Text, answered, by_words, is_blind, letters, within

LIMIT = 2000
PROMPT = """Text from a financial report:

{text}

Question: {question}
Reply with the number only, exactly as it is written in the text. If the text does not show it, reply "not given"."""


def questions(count: int) -> list[dict[str, Any]]:
    import finance

    found = []
    for document in finance.load():
        own = []
        for question in document["questions"]:
            if question["kind"] != "table":
                continue
            asked = question.get("evidence")
            for number, cell in enumerate([asked] if asked else question["evidence_groups"]):
                if len(cell) < 3 or not re.search(r"\d", cell[0]):
                    continue
                text = question["question"] if asked else f"What is \u201c{cell[1]}\u201d for {' '.join(cell[2:])}?"
                own.append({"id": f"{question['id']}/{number}", "path": document["path"], "document": document["id"],
                            "question": text, "cell": cell, "real": bool(asked)})
        cells = {tuple(q["cell"]): q for q in sorted(own, key=lambda q: q["real"])}  # each cell once
        found += sorted(cells.values(), key=lambda q: (not q["real"], _order(q["id"])))[:3]
    return sorted(found, key=lambda q: _order(q["id"]))[:count]


FORMS = {
    "Governing Law": 'Reply with the name of the state or country only.',
    "Renewal Term": 'Reply with the length of one renewal only, as a number and a unit of time.',
    "Notice Period To Terminate Renewal": 'Reply with the length of the notice only, as a number and a unit of time.',
}
CONTRACT = """Text from a contract:

{text}

Question: {question}
{form} If the text does not say it, reply "not given"."""
_DAYS = {"day": 1, "week": 7, "month": 30, "year": 360}
_WORDS = {word: number for number, word in enumerate(
    "one two three four five six seven eight nine ten eleven twelve".split(), 1)}


def lengths(text: str) -> set[int]:
    """The lengths of time in a text, in days. A year is twelve months of thirty."""
    text = re.sub(r"[a-z]+", lambda m: str(_WORDS.get(m[0], m[0])), text.lower())
    return {int(n) * _DAYS[unit] for n, unit in re.findall(r"(\d+)\W*(?:calendar |business )?(day|week|month|year)", text)}


def contract_questions(count: int) -> list[dict[str, Any]]:
    import contracts

    answers, found = contracts.short_answers(), []
    for document in contracts.load():
        for question in document["questions"]:
            answer = answers[question["id"]]
            if question["kind"] not in FORMS or not (
                    re.search(r"[A-Za-z]{3}", answer) if question["kind"] == "Governing Law" else lengths(answer)):
                continue
            found.append({**question, "path": document["path"], "document": document["id"], "answer": answer})
    return sorted(found, key=lambda q: _order(q["id"]))[:count]


def contract_outcome(reply: str, question: dict[str, Any]) -> str:
    if re.search(r"not (?:given|stated|specified)", reply.lower()) or not reply:
        return "none"
    if question["kind"] == "Governing Law":
        # "New York; Delaware" names two, and both have to be there. "Ontario" is enough for "Ontario, Canada".
        places = [letters(re.sub(r".*\bof (?!Columbia)", "", place.split(",")[0])) for place in question["answer"].split(";")]
        given = letters(re.sub(r"\bP\.?R\.?C\b", "China", reply))
        return "right" if all(place in given for place in places) else "wrong"
    return "right" if lengths(reply) and lengths(reply) <= lengths(question["answer"]) else "wrong"


def _order(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def group(cell: list[str], texts: list[Text]) -> str:
    value, row, column = [cell[0]], letters(cell[1]), letters(cell[-1])
    for text in texts:
        for record in records(text.plain):
            if row not in letters(record.text):
                continue
            for name, content in record.cells:
                label, _, rest = content.rpartition(": ")
                if column in letters(name + label) and Text(rest).holds(value):
                    return "named"
    return "whole" if any(text.holds(cell) for text in texts) else "missing"


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").strip(".") for n in re.findall(r"\d[\d,.]*", text)}


def outcome(reply: str, cell: list[str]) -> str:
    given = _numbers(reply)
    if not given:
        return "none"
    return "right" if given == _numbers(cell[0]) else "wrong"


def ask(model: str, out: Path, files: list[str], count: int, contracts: bool) -> None:
    from jinja2 import Environment
    from llama_cpp import Llama

    llm = Llama(model, n_ctx=4096, n_batch=512, seed=1, verbose=False)
    template = Environment(extensions=["jinja2.ext.loopcontrols"]).from_string(llm.metadata["tokenizer.chat_template"])
    done = {(a["id"], a["tool"]) for a in map(json.loads, out.read_text().splitlines())} if out.exists() else set()
    tools = {Path(name).stem: json.loads(Path(name).read_text(encoding="utf-8")) for name in files}
    with out.open("a", encoding="utf-8") as file:
        for question in contract_questions(count) if contracts else questions(count):
            for tool, results in tools.items():
                if (question["id"], tool) in done or question["path"] not in results:
                    continue
                chunks = [c for c in results[question["path"]].get("chunks", []) if c.strip()]
                texts = within(LIMIT, chunks, by_words(chunks, [question["question"]])[0])
                shown = "\n\n".join(t.plain for t in texts)
                content = CONTRACT.format(text=shown, question=question["question"], form=FORMS[question["kind"]]) \
                    if contracts else PROMPT.format(text=shown, question=question["question"])
                prompt = template.render(messages=[{"role": "user", "content": content}], add_generation_prompt=True,
                                         enable_thinking=False, bos_token="")
                llm.reset()
                reply = llm(prompt, temperature=0, max_tokens=40)["choices"][0]["text"].strip()
                file.write(json.dumps({**question, "tool": tool, "reply": reply, "shown": group(question["cell"], texts)
                                       if not contracts else "whole" if answered(question, texts) else "missing",
                                       "outcome": contract_outcome(reply, question) if contracts
                                       else outcome(reply, question["cell"])}, ensure_ascii=False) + "\n")
                file.flush()


def score(answers: list[dict[str, Any]]) -> None:
    def line(name: str, own: list[dict[str, Any]]) -> None:
        counts = Counter(a["outcome"] for a in own)
        print(f"{name:32}{len(own):5}" + "".join(f"{100 * counts[o] / len(own):8.1f}%" for o in ("right", "wrong", "none")))

    print(f"{'':32}{'':5}{'right':>9}{'wrong':>9}{'none':>9}")
    for tool in dict.fromkeys(a["tool"] for a in answers):
        own = [a for a in answers if a["tool"] == tool]
        line(tool, own)
        line("   blind", [a for a in own if is_blind(a["document"])])
    for shown in ("named", "whole", "missing"):
        own = [a for a in answers if a["shown"] == shown]
        if own:
            line(f"shown: {shown}", own)
    # The same question both ways, so that easy questions do not decide.
    pairs: dict[str, list[float]] = defaultdict(list)
    by_question: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for answer in answers:
        by_question[answer["id"]].append(answer)
    for own in by_question.values():
        right = {s: [a["outcome"] == "right" for a in own if a["shown"] == s] for s in ("named", "whole")}
        if right["named"] and right["whole"]:
            pairs[own[0]["document"]].append(sum(right["named"]) / len(right["named"]) - sum(right["whole"]) / len(right["whole"]))
    documents, draw = list(pairs.values()), Random(0)
    if documents:
        def mean(chosen: list[list[float]]) -> float:
            values = [v for document in chosen for v in document]
            return 100 * sum(values) / len(values)

        drawn = sorted(mean(draw.choices(documents, k=len(documents))) for _ in range(2000))
        print(f"\nThe same question, named minus whole: {mean(documents):+.1f} points right "
              f"(95%: {drawn[50]:+.1f} to {drawn[1949]:+.1f}), {sum(map(len, documents))} questions")


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("command", choices=("ask", "score"))
    parser.add_argument("files", nargs="+")
    parser.add_argument("--count", type=int, default=200, help="how many questions")
    parser.add_argument("--dataset", choices=("finance", "contracts"), default="finance")
    options = parser.parse_args()
    if options.command == "ask":
        ask(options.files[0], Path(options.files[1]), options.files[2:], options.count,
            options.dataset == "contracts")
    else:
        for name in options.files:
            print(name)
            score([json.loads(line) for line in Path(name).read_text(encoding="utf-8").splitlines()])


if __name__ == "__main__":
    main()
