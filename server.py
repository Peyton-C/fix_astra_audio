# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["mcp>=2.3,<3"]
# ///
"""MCP server that converts audio files to/from base64 without the model ever
having to produce (and truncate) the base64 itself."""

import base64
import binascii
import hashlib
import mimetypes
from pathlib import Path

from mcp.server.mcpserver import MCPServer

mcp = MCPServer("audio-base64")

# Codex caps a message at 8 MiB; leave headroom for the JSON envelope.
# Must be a multiple of 4 so every chunk is independently decodable base64.
CHUNK_CHARS = 7 * 1024 * 1024

SUPPORTED_MIME = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".pcm": "audio/pcm",
    # Same container as .m4a; assumes the file is audio-only.
    ".mp4": "audio/mp4",
}

AUDIO_MIME = {
    **SUPPORTED_MIME,
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/opus",
    ".flac": "audio/flac",
    ".aiff": "audio/aiff",
    ".aif": "audio/aiff",
    ".caf": "audio/x-caf",
}


def _mime(path: Path) -> str:
    return AUDIO_MIME.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def _resolve(path: str) -> Path:
    return Path(path).expanduser().resolve()


@mcp.tool()
def audio_to_base64(path: str, output_path: str | None = None, data_uri: bool = False, chunk: int = 0) -> dict:
    """Encode an audio file as base64.

    PREFER passing `output_path`: the base64 is written straight to that file and
    only a short summary comes back, so nothing gets truncated in your context.
    Then have your code read the base64 from that file instead of pasting it.

    Without `output_path`, the base64 is returned inline in chunks of at most
    7 MiB. If `total_chunks` > 1, call again with `chunk` = 1, 2, ... and
    concatenate the `base64` fields in order (each chunk is also valid base64
    on its own, so they can be fed to base64_to_audio with append=True).

    Args:
        path: Audio file to encode.
        output_path: Optional file to write the full base64 text to.
        data_uri: Prefix with `data:<mime>;base64,` (file output or single-chunk only).
        chunk: Zero-based chunk index for inline output.
    """
    src = _resolve(path)
    if not src.is_file():
        raise FileNotFoundError(f"No such file: {src}")

    raw = src.read_bytes()
    mime = _mime(src)
    encoded = base64.b64encode(raw).decode("ascii")
    total_chunks = max(1, -(-len(encoded) // CHUNK_CHARS))

    result = {
        "source": str(src),
        "mime_type": mime,
        "format": src.suffix.lstrip(".").lower(),
        "bytes": len(raw),
        "base64_length": len(encoded),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "officially_supported": src.suffix.lower() in SUPPORTED_MIME,
    }
    if not result["officially_supported"]:
        result["warning"] = (
            f"{src.suffix or 'This file type'} is not an officially supported audio format "
            f"({', '.join(SUPPORTED_MIME)}); the model will likely reject it. Convert it first."
        )
    if output_path:
        if data_uri:
            encoded = f"data:{mime};base64,{encoded}"
        dst = _resolve(output_path)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(encoded, encoding="ascii")
        result["output_path"] = str(dst)
        return result

    if not 0 <= chunk < total_chunks:
        raise ValueError(f"chunk must be in [0, {total_chunks - 1}]")
    if data_uri and total_chunks > 1:
        raise ValueError("data_uri is only supported when the output fits in one chunk; use output_path instead")
    piece = encoded[chunk * CHUNK_CHARS : (chunk + 1) * CHUNK_CHARS]
    result.update(
        chunk=chunk,
        total_chunks=total_chunks,
        next_chunk=chunk + 1 if chunk + 1 < total_chunks else None,
        base64=f"data:{mime};base64,{piece}" if data_uri else piece,
    )
    return result


@mcp.tool()
def base64_to_audio(
    output_path: str, base64_data: str | None = None, input_path: str | None = None, append: bool = False
) -> dict:
    """Decode base64 back into an audio file (useful to verify a round trip).

    Provide exactly one of `base64_data` or `input_path` (a file containing the
    base64 text, e.g. one written by audio_to_base64). A `data:...;base64,`
    prefix is accepted. For data split into chunks, send chunk 0 normally and
    the rest with append=True. Compare the returned sha256 with the original's.
    """
    if (base64_data is None) == (input_path is None):
        raise ValueError("Provide exactly one of base64_data or input_path")

    text = base64_data if base64_data is not None else _resolve(input_path).read_text(encoding="ascii")
    text = text.strip()
    if text.startswith("data:") and "," in text:
        text = text.split(",", 1)[1]
    text = "".join(text.split())

    try:
        raw = base64.b64decode(text, validate=True)
    except binascii.Error as e:
        raise ValueError(
            f"Invalid base64 ({len(text)} chars, len % 4 = {len(text) % 4}); likely truncated or corrupted: {e}"
        ) from e

    dst = _resolve(output_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with dst.open("ab" if append else "wb") as f:
        f.write(raw)
    full = dst.read_bytes()
    return {"output_path": str(dst), "bytes": len(full), "sha256": hashlib.sha256(full).hexdigest()}


if __name__ == "__main__":
    mcp.run()
