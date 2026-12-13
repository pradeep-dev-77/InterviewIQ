import io
import re

from pypdf import PdfReader

MAX_CHARS = 12000


def extract_text(filename, data):
    """Return clean text from an uploaded PDF or TXT file. Raises ValueError with a friendly message."""
    name = (filename or "").lower()
    if name.endswith(".pdf"):
        if not data.startswith(b"%PDF"):
            raise ValueError("That file is not a valid PDF")
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise ValueError("Password-protected PDFs are not supported")
            text = "\n".join((page.extract_text() or "") for page in reader.pages[:10])
        except ValueError:
            raise
        except Exception:
            raise ValueError("Could not read this PDF")
    elif name.endswith(".txt"):
        text = data.decode("utf-8", errors="ignore")
    else:
        raise ValueError("Please upload a PDF or TXT file")

    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < 50:
        raise ValueError("No readable text found (scanned image PDFs are not supported)")
    return text[:MAX_CHARS]
