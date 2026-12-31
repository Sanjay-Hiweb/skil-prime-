# Architecture

```mermaid
flowchart TD
  A[Antigravity or MCP client] --> B[Blood MCP stdio server]
  B --> C[Python job worker]
  D[CLI] --> C
  C --> E[Validated timeline]
  E --> F[Blender]
  E --> G[Motion graphics]
  E --> H[Local media and optional adapters]
  F --> I[FFmpeg assembly]
  G --> I
  H --> I
  I --> J[MP4 and editable shot data]
```

The Blood server exposes typed tool descriptions and coordinates local Python workers. JSON requests are validated before rendering. Each job has its own directory and state. The timeline describes shot frame counts and start frames, making assembly independent of rendering engine.

The local process runs with the user's permissions. Treat installed dependencies, locally configured workflows and assets as trusted inputs. Keep credentials out of scripts and do not expose the stdio server to the public internet. The optional ComfyUI adapter communicates with the loopback service and depends on the workflow selected by the operator. Do not configure untrusted custom nodes.

Procedural Blender scenes intentionally use stylized materials for fast previews. Quality tiers control dimensions and renderer settings. The project prioritizes reproducible previews and editable assets.
