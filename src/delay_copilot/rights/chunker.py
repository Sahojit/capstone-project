"""Clause-level chunker over the regulation corpus (design decision 6).

One chunk is one citable clause: an EU article paragraph, a DGCA numbered paragraph, a
CJEU judgment paragraph, or a US CFR section paragraph. The clause number is kept in
metadata because the final answer cites it.
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from delay_copilot.config import PACKAGE_DIR

CORPUS_DIR = PACKAGE_DIR / "rights" / "corpus"


@dataclass(frozen=True)
class Chunk:
    doc_id: str
    jurisdiction: str
    document: str
    revision: str
    clause: str
    section: str
    text: str

    @property
    def key(self) -> str:
        return f"{self.doc_id}:{self.clause}"


@dataclass(frozen=True)
class Doc:
    doc_id: str
    jurisdiction: str
    document: str
    revision: str
    filename: str


DOCS = {
    "eu261": Doc(
        "eu261",
        "EU261",
        "Regulation (EC) No 261/2004",
        "OJ L 46, 17.2.2004 (original text)",
        "eu261_regulation_261_2004.txt",
    ),
    "sturgeon": Doc(
        "sturgeon",
        "EU261",
        "CJEU Joined Cases C-402/07 and C-432/07 (Sturgeon)",
        "Judgment of 19 November 2009",
        "eu261_cjeu_c402_07_sturgeon.txt",
    ),
    "dgca": Doc(
        "dgca",
        "DGCA",
        "DGCA CAR Section 3 Series M Part IV",
        "Issue I, 6 Aug 2010; Rev. 4, 25 Jan 2023; effective 15 Feb 2023",
        "dgca_car_s3_m_iv_rev4.txt",
    ),
    "us250": Doc("us250", "US_DOT", "14 CFR Part 250 (Oversales)", "", "us_14cfr_part250.txt"),
    "us259": Doc(
        "us259",
        "US_DOT",
        "14 CFR Part 259 (Enhanced protections for airline passengers)",
        "",
        "us_14cfr_part259.txt",
    ),
    "us260": Doc(
        "us260",
        "US_DOT",
        "14 CFR Part 260 (Refunds for airline fare and ancillary service fees)",
        "",
        "us_14cfr_part260.txt",
    ),
}


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _chunk(doc: Doc, clause: str, section: str, text: str, revision: str = "") -> Chunk:
    return Chunk(
        doc.doc_id, doc.jurisdiction, doc.document, revision or doc.revision, clause, section,
        _squash(text),
    )  # fmt: skip


# --------------------------------------------------------------------------- EU regulation


def chunk_eu261(doc: Doc, raw: str) -> list[Chunk]:
    chunks: list[Chunk] = []
    start = raw.index("Whereas:")
    adopted = raw.index("HAVE ADOPTED THIS REGULATION:")
    done = raw.index("Done at Strasbourg")
    for line in raw[start:adopted].splitlines():
        if m := re.match(r"^\((\d+)\) (.*)", line):
            chunks.append(_chunk(doc, f"Recital {m.group(1)}", "Recitals", m.group(2)))
    body = raw[adopted:done]
    articles = re.split(r"^Article (\d+)\s*$", body, flags=re.M)
    for number, text in zip(articles[1::2], articles[2::2], strict=True):
        lines = [ln for ln in text.strip().splitlines() if ln.strip()]
        title, lines = lines[0].strip(), lines[1:]
        section = f"Article {number} {title}"
        paragraphs: list[tuple[str, list[str]]] = []
        for ln in lines:
            if m := re.match(r"^(\d+)\. (.*)", ln):
                paragraphs.append((m.group(1), [m.group(2)]))
            elif paragraphs:
                paragraphs[-1][1].append(ln)
            else:
                paragraphs.append(("", [ln]))
        if len(paragraphs) == 1 and paragraphs[0][0] == "" and number == "2":
            definitions: list[tuple[str, list[str]]] = []
            for ln in lines[1:]:
                if m := re.match(r"^\(([a-z])\) (.*)", ln):
                    definitions.append((m.group(1), [m.group(2)]))
                elif definitions:
                    definitions[-1][1].append(ln)
            for letter, parts in definitions:
                chunks.append(_chunk(doc, f"Article 2({letter})", section, " ".join(parts)))
            continue
        for para, parts in paragraphs:
            clause = f"Article {number}({para})" if para else f"Article {number}"
            chunks.append(_chunk(doc, clause, section, " ".join(parts)))
    return chunks


# --------------------------------------------------------------------------- CJEU judgment


def chunk_sturgeon(doc: Doc, raw: str) -> list[Chunk]:
    chunks: list[Chunk] = []
    expected, current = 1, None
    for line in raw.splitlines():
        m = re.match(r"^\s*(\d{1,2})\s+(?=\S)", line)
        if m and int(m.group(1)) == expected and not re.match(r"^\s*\d+\.", line):
            if current:
                chunks.append(current)
            current = _chunk(doc, f"para {expected}", "Judgment", line.strip()[len(m.group(1)) :])
            expected += 1
        elif current and line.strip() and not line.startswith(("On those grounds", " 1. ")):
            if re.match(r"^\s*(\d+\.|On those grounds|\[Signatures\])", line):
                chunks.append(current)
                current = None
                continue
            current = _chunk(doc, current.clause, current.section, current.text + " " + line)
    if current:
        chunks.append(current)
    return chunks


# --------------------------------------------------------------------------- DGCA CAR

_DGCA_NOISE = re.compile(
    r"^\s*(Rev\. 4, dated.*|CIVIL AVIATION REQUIREMENTS.*|SERIES .M. PART IV.*|\d+)\s*$"
)


def chunk_dgca(doc: Doc, raw: str) -> list[Chunk]:
    lines = raw.splitlines()
    first = next(i for i, ln in enumerate(lines) if re.match(r"^\s*1\.\s+INTRODUCTION", ln))
    clauses: list[tuple[str, str, list[str]]] = []
    section = ""
    for ln in lines[first:]:
        if _DGCA_NOISE.match(ln) or "(Arun Kumar)" in ln or "Director General of Civil" in ln:
            continue
        if re.match(r"^\s{0,2}\d+\.\s+[A-Z][A-Z ]+$", ln):  # "3. REQUIREMENTS"
            continue
        m = re.match(r"^\s{0,2}(\d+(?:\.\d+){1,3})\s+(\S.*)$", ln)
        if m:
            number, rest = m.group(1), m.group(2).strip()
            is_heading = number.count(".") == 1 and len(rest) <= 45 and not re.search(r"[.,]", rest)
            if is_heading:
                section = f"{number} {rest}"
                continue
            clauses.append((number, section, [rest]))
        elif clauses and ln.strip():
            clauses[-1][2].append(ln.strip())
    return [_chunk(doc, n, s, " ".join(parts)) for n, s, parts in clauses]


# --------------------------------------------------------------------------- US CFR

_US_SECTION = re.compile(r"§ (\d{3}\.\d+[a-z]?)\s+([A-Z][^\n]*?\.)(?=\s)")
_US_CITATION = re.compile(r"\s*\[(?:DOT|ER)[^\]]*\]")


def _split_lettered(body: str) -> list[tuple[str, str]]:
    """Split a section body at its top-level (a), (b), (c)... paragraphs, in sequence."""
    lines = body.splitlines()
    parts: list[tuple[str, list[str]]] = [("", [])]
    expected = "a"
    for ln in lines:
        m = re.match(r"^\s*\(([a-z])\)\s", ln)
        if m and m.group(1) == expected and expected <= "z":
            parts.append((m.group(1), [ln]))
            expected = chr(ord(expected) + 1)
        else:
            parts[-1][1].append(ln)
    return [(letter, "\n".join(ls)) for letter, ls in parts if "".join(ls).strip()]


def _split_definitions(body: str) -> list[tuple[str, str]]:
    terms: list[tuple[str, list[str]]] = []
    for ln in body.splitlines():
        m = re.match(r"^\s*([A-Z][A-Za-z' ,-]{2,70}?) (means|includes|mean)\b", ln)
        if m:
            terms.append((m.group(1), [ln]))
        elif terms:
            terms[-1][1].append(ln)
    return [(t, "\n".join(ls)) for t, ls in terms]


def chunk_us(doc: Doc, raw: str) -> list[Chunk]:
    source = re.search(r"Source:\s*(.*?unless otherwise noted)\.", raw)
    revision = f"Source: {_squash(source.group(1))}, unless otherwise noted" if source else ""
    matches = list(_US_SECTION.finditer(raw))
    chunks: list[Chunk] = []
    seen: set[str] = set()
    for i, m in enumerate(matches):
        number, title = m.group(1), m.group(2)
        if number in seen:
            continue
        seen.add(number)
        end = matches[i + 1].start() if i + 1 < len(matches) else len(raw)
        body = _US_CITATION.sub("", raw[m.end() : end])
        section = f"§ {number} {title}"
        if title.startswith("Definitions"):
            for term, text in _split_definitions(body):
                chunks.append(_chunk(doc, f"§ {number} {term}", section, text, revision))
            continue
        for letter, text in _split_lettered(body):
            clause = f"§ {number}({letter})" if letter else f"§ {number}"
            chunks.append(_chunk(doc, clause, section, text, revision))
    return chunks


_CHUNKERS = {
    "eu261": chunk_eu261,
    "sturgeon": chunk_sturgeon,
    "dgca": chunk_dgca,
    "us250": chunk_us,
    "us259": chunk_us,
    "us260": chunk_us,
}


def read_corpus(directory: Path = CORPUS_DIR) -> list[Chunk]:
    chunks: list[Chunk] = []
    for doc_id, doc in DOCS.items():
        raw = (directory / doc.filename).read_text()
        chunks += [c for c in _CHUNKERS[doc_id](doc, raw) if len(c.text) > 20]
    return chunks


@lru_cache
def corpus() -> dict[str, Chunk]:
    """Every chunk by key. Keys are unique; a duplicate means the chunker is wrong."""
    index: dict[str, Chunk] = {}
    for chunk in read_corpus():
        if chunk.key in index:
            raise ValueError(f"duplicate clause key {chunk.key}")
        index[chunk.key] = chunk
    return index


def lookup(doc_id: str, clause: str) -> Chunk:
    try:
        return corpus()[f"{doc_id}:{clause}"]
    except KeyError:
        raise KeyError(f"clause {clause!r} not found in {doc_id!r}") from None
