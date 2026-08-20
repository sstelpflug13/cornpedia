#!/usr/bin/env python3
"""Build cornpedia.sqlite from the seed workbook + public extracts."""

from cornpedia.ingest.build import build

if __name__ == "__main__":
    build()
