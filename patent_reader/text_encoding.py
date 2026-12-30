"""Negotiate compression only for verified reader text and provisional publication data."""
import gzip
import re
import struct
import zlib

from fastapi import Request, Response

MIN_BYTES = 1024


def accepts_gzip(request: Request) -> bool:
    # Only opt in on an explicit gzip token. A specific refusal overrides '*'.
    for value in request.headers.getlist('accept-encoding'):
        for item in value.split(','):
            coding, sep, weight = item.strip().lower().partition(';')
            if coding.strip() != 'gzip':
                continue
            if not sep:
                return True
            match = re.fullmatch(r'\s*q\s*=\s*(0(?:\.\d{0,3})?|1(?:\.0{0,3})?)\s*', weight)
            return bool(match and float(match[1]) > 0)
    return False


def text_response(request: Request, data: bytes) -> Response:
    headers = {'Vary': 'Accept-Encoding'}
    if len(data) >= MIN_BYTES and accepts_gzip(request):
        data = gzip.compress(data, compresslevel=4, mtime=0)
        headers['Content-Encoding'] = 'gzip'
    return Response(data, media_type='application/json', headers=headers)


class PreviewGzip:
    """One gzip member. Only the public preview is compressed.

    FULL_FLUSH ends the preview at a byte boundary without ending the member.
    Continue with raw level-zero DEFLATE blocks so the one-use PDF ticket
    never enters a compression dictionary. Finish with the RFC 1952 trailer.
    """

    def __init__(self) -> None:
        self.tail = zlib.compressobj(0, wbits=-15)
        self.size = 0
        self.crc = 0

    def preview(self, data: bytes) -> bytes:
        self.size = len(data)
        self.crc = zlib.crc32(data)
        encoder = zlib.compressobj(4, wbits=31)
        return encoder.compress(data) + encoder.flush(zlib.Z_FULL_FLUSH)

    def store(self, data: bytes, *, final: bool = False) -> bytes:
        self.size += len(data)
        self.crc = zlib.crc32(data, self.crc)
        chunk = self.tail.compress(data)
        if not final:
            return chunk + self.tail.flush(zlib.Z_SYNC_FLUSH)
        return chunk + self.tail.flush() + struct.pack('<II', self.crc, self.size & 0xffffffff)
