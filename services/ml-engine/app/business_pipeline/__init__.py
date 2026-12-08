"""ClauzaGuard Business Mode AI/ML Pipeline (Stages B1-B6).

Strictly isolated from Consumer Mode (`app/pipeline/`), reusing only read-only
shared primitives (Docling OCR singleton, BAAI/bge-m3 embedder, PII validator).
"""
