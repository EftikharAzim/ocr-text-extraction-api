# Design Documentation

Design docs for the OCR Text Extraction API. Diagrams are written in
[Mermaid](https://mermaid.js.org/) so they render directly on GitHub and stay
version-controlled alongside the code (no binary image files to drift).

Read them in this order:

1. **[01-architecture.md](01-architecture.md)** — the big picture: components,
   how they relate, deployment topology, and the key design decisions with
   their trade-offs. Start here.
2. **[02-request-flow.md](02-request-flow.md)** — what happens to a single
   request, as a flowchart and as sequence diagrams (image, cache hit, batch,
   PDF, URL). Read this to understand control flow.
3. **[03-data-models.md](03-data-models.md)** — the request/response shapes,
   how they relate, and the error-code catalogue.
4. **[04-module-guide.md](04-module-guide.md)** — file-by-file map: what each
   module owns and why it exists. Use this as a reference while reading code.

If you only have five minutes, read the [Architecture overview](01-architecture.md#1-system-context)
and the [request flowchart](02-request-flow.md#1-end-to-end-flowchart).

> Diagrams render automatically on GitHub. In an editor, use a Mermaid preview
> extension (VS Code: "Markdown Preview Mermaid Support").
