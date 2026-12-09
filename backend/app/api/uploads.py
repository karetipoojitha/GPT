"""Reading a raw request body (a file or a recording) with a size limit.

The browser sends the bytes as-is, not as a form upload, so no extra package
(python-multipart) is needed. The body is read piece by piece, so a huge upload is
stopped early instead of being loaded into memory first.
"""
from fastapi import HTTPException, Request


async def read_body(request: Request, limit: int, what: str = "file") -> bytes:
    too_big = HTTPException(413, detail=f"The {what} is too big (the limit is {limit // 1_000_000} MB).")
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise too_big
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > limit:
            raise too_big
    if not data:
        raise HTTPException(400, detail=f"The {what} is empty.")
    return bytes(data)
