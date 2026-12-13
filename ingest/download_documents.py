"""Retrieve and validate the official NIST documents; lock their exact bytes."""
import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

from PyPDF2 import PdfReader

DIRECTORY = Path(__file__).resolve().parent / "corpus"
MAX_BYTES = 30 * 1024 * 1024


def fetch_corpus(record_hashes=False):
    manifest = DIRECTORY / "manifest.json"
    documents = json.loads(manifest.read_text())
    for doc in documents:
        target = DIRECTORY / doc["file"]
        if not target.exists():
            request = Request(doc["url"], headers={"User-Agent": "DocWizard educational corpus/1.0"})
            with urlopen(request, timeout=90) as response:
                data = response.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES or not data.startswith(b"%PDF-"):
                raise ValueError(f"Invalid PDF: {doc['id']}")
            temp = target.with_suffix(".tmp")
            temp.write_bytes(data)
            try:
                check_document(temp, doc, record_hashes)
                temp.replace(target)
            finally:
                temp.unlink(missing_ok=True)
        check_document(target, doc, record_hashes)
        print(f"{doc['id']}: {doc['pages']} PDF pages, SHA-256 {doc['sha256']}")
    if record_hashes:
        manifest.write_text(json.dumps(documents, indent=2) + "\n")


def check_document(path, doc, record_hashes=False):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if doc.get("sha256") and doc["sha256"] != digest:
        raise ValueError(f"Checksum mismatch: {doc['id']}")
    if not record_hashes and not doc.get("sha256"):
        raise ValueError(f"Missing locked checksum: {doc['id']}")
    reader = PdfReader(str(path))
    if len(reader.pages) != doc["pages"]:
        raise ValueError(f"Unexpected page count: {doc['id']}")
    if not any((page.extract_text() or "").strip() for page in reader.pages[:5]):
        raise ValueError(f"No text in first pages: {doc['id']}")
    doc["sha256"] = digest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record-hashes", action="store_true")
    fetch_corpus(parser.parse_args().record_hashes)
