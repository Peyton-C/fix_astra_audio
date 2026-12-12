# Fix Astra Audio
Properly give ChatGPT 6.3 Astra audio, because Codex (v0.177.3) currently can't.

A tiny MCP server that converts audio files to and from base64.

Codex has no built-in audio tool. When it tries to base64-encode audio on its own, the output gets truncated if its above 1 MiB. The file it sends is then corrupt, and you get a vague "couldn't process audio" error that it usually misreads. This server does the encoding outside the model. It can write the result straight to a file, so the full string never has to pass through the model's context.

## Requirements

- [uv](https://docs.astral.sh/uv/). Dependencies are declared inline in `server.py`, so there's nothing to install.

## Setup (Codex CLI)

```sh
codex mcp add audio_base64 -- uv run --script /path/to/fix_astra_audio/server.py
```

## Tools
### `audio_to_base64`
| Param | Default | Description |
| --- | --- | --- |
| `path` | — | Audio file to encode |
| `output_path` | `null` | Write the full base64 to this file and return only a summary **(recommended)** |
| `data_uri` | `false` | Prefix the base64 with `data:<mime>;base64,` |
| `chunk` | `0` | Which chunk to return when the base64 comes back in the response |

Every call returns the MIME type, size in bytes, base64 length and sha256 hash.

- **With `output_path`**, the base64 is written to disk. Nothing large comes back in the response, so nothing can get truncated.
- **Without `output_path`**, the base64 comes back in the response, at most 7 MiB per call. Codex caps each message at 8 MiB. Bigger files are split into numbered chunks: keep calling with `chunk = next_chunk` until it's `null`, then join the pieces in order. Chunk boundaries fall on multiples of 4 characters, so each chunk is also valid base64 on its own.

### `base64_to_audio`
| Param | Default | Description |
| --- | --- | --- |
| `output_path` | — | Where to write the decoded audio |
| `base64_data` | `null` | The base64 text (a `data:` URI prefix is accepted) |
| `input_path` | `null` | A file containing the base64 text |
| `append` | `false` | Append to `output_path` instead of overwriting it, for rebuilding a file from chunks |

Give either `base64_data` or `input_path`, not both. Use this tool to check a round trip: the sha256 it returns should match the original's. If the base64 has been truncated or corrupted, the tool returns an error instead of writing a broken file.

## Supported formats
These are the officially supported audio formats:

| File extension | Media type |
| --- | --- |
| `.wav` | `audio/wav` |
| `.mp3` | `audio/mpeg` |
| `.m4a` | `audio/mp4` |
| `.webm` | `audio/webm` |
| `.ogg` | `audio/ogg` |
| `.pcm` | `audio/pcm` |

`.mp4` is also treated as supported and sent as `audio/mp4`, since an audio-only `.mp4` uses the same container as `.m4a`. The server doesn't check for a video track, so make sure the file is audio-only.

Other files (flac, aac, opus, aiff, etc.) are still encoded, but the response sets `officially_supported: false` and includes a warning, since the model will likely reject them. Convert those to one of the formats above first.
