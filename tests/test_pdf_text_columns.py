"""Pages with two columns of text and numbers between them, and what stands around the text."""

from docchunker import DocChunker
from tests.conftest import make_pdf

LEFT = ("the speculative thread goes on with the", "work while the head thread waits for its", "result, and a check at the end decides",
        "whether both can be joined or the work", "has to be done again from the point where", "the two threads went apart earlier")
RIGHT = ("memory elements are marked when they are", "read, so that a later write can be seen", "and the thread that read too early is",
         "stopped before it does any harm to the", "values that others depend on, which costs", "far less than a second full pass")


def test_every_fifth_line_numbered_between_two_columns(text_of):
    lines = [(60, 80 + 12 * i, LEFT[i % 6]) for i in range(30)] + [(320, 80 + 12 * i, RIGHT[i % 6]) for i in range(30)]
    text = text_of([*lines, *((-296, 80 + 12 * (n - 1), str(n)) for n in range(5, 31, 5))])
    text = " ".join(text.split())
    assert not any(f" {n} " in text for n in range(5, 31, 5))
    assert " ".join(LEFT[:3]) in text and " ".join(RIGHT[:3]) in text


def test_every_row_of_a_table_numbered(text_of):
    cells = [(50, 80, "Age"), (-200, 80, "Women"), (-300, 80, "Men")]
    for n in range(1, 31):
        cells += [(-62, 80 + 14 * n, str(n)), (-200, 80 + 14 * n, f"{n * 7},100"), (-300, 80 + 14 * n, f"{n * 9},200")]
    assert "Age: 15 | Women: 105,100 | Men: 135,200" in text_of(cells)


def test_numbered_list_beside_a_column_of_text(text_of):
    left = [(60, 100 + 12 * i, LEFT[i % 6]) for i in range(24)]
    right = []
    for i in range(24):
        right.append((334, 100 + 12 * i, RIGHT[i % 6]))
        if i % 6 == 0:
            right.append((318, 100 + 12 * i, f"{i // 6 + 1}."))
    text = text_of(left + right)
    assert "|" not in text
    text = " ".join(text.split())
    assert " ".join(LEFT[:3]) in text and " ".join(RIGHT[:3]) in text


def test_page_header_and_footer_make_no_chunk_of_their_own(tmp_path):
    pages = [[(50, 40, "Marlow Supply", 8), (50, 130, f"Terms part {n}", 16, True),
              *((50, 160 + 12 * i, f"{line} {n}") for i, line in enumerate(LEFT)), (50, 815, f"Marlow Supply, page {n} of 3", 7)]
             for n in (1, 2, 3)]
    make_pdf(tmp_path / "terms.pdf", pages)
    chunks = [c.text for c in DocChunker(chunk_size=1000).process_document(str(tmp_path / "terms.pdf"))]
    assert len(chunks) == 3
    assert chunks[0].startswith("H1: Terms part 1\n---\nMarlow Supply")
    assert "Marlow Supply" not in chunks[1] + chunks[2]
