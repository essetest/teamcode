# Third-party notices

TeamCode is licensed under the Apache License 2.0 (`LICENSE`, `NOTICE`). This file covers software by others.
The VS Code extension has its own list: `vscode-extension/THIRD-PARTY-NOTICES.md`.

## 1. Code included in this repository

### projectmem (MIT)
- Used in: `teamcode/mask.py`, some of the credential patterns (from `src/projectmem/redaction.py`, modified)
- Source: https://github.com/riponcm/projectmem

    MIT License

    Copyright (c) 2026 projectmem contributors

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.

### Team Memory (Apache-2.0)
- Used in: `teamcode/mask.py`, some of the credential patterns (from `internal/secrets/secrets.go`, ported from Go to Python and modified)
- Source: https://github.com/team-memory/team-memory
- License text: `LICENSE`. Its notice is reproduced in `NOTICE`.

## 2. Software downloaded when you build or run TeamCode

None of this is stored in this repository. The build and setup scripts download it from the original publishers, and each part keeps its own license.

| Component | Used for | License |
|---|---|---|
| OpenCode (npm `@opencode/cli-*`) | Chat engine, run as a separate process | MIT |
| code-server | VS Code in the browser | MIT |
| llama.cpp | Model server | MIT |
| Gitea | Optional built-in Git server | MIT |
| nginx | Reverse proxy | BSD-2-Clause |
| PostgreSQL, pgvector | Database | PostgreSQL License |
| Docker CLI | Starts sandbox containers | Apache-2.0 |
| OpenSSH client | Git over SSH | BSD-style (OpenSSH license) |
| nss_wrapper | Gives the container user a name for the SSH client | BSD-3-Clause |
| Maven | Java builds | Apache-2.0 |
| Eclipse Temurin (OpenJDK) | Java runtime | GPL-2.0 with Classpath Exception |
| JaCoCo | Test coverage | EPL-2.0 |
| PIT, pitest-junit5-plugin | Mutation tests | Apache-2.0 |
| JUnit 5, JUnit 4, Hamcrest, Maven plugins | Starter files for repositories without a `pom.xml` | EPL-2.0, EPL-1.0, BSD-3-Clause, Apache-2.0 |
| SpotBugs | Static analysis | LGPL-2.1 |
| Find Security Bugs (`findsecbugs-plugin`) | Security rules for SpotBugs | LGPL |
| Ubuntu, Alpine and Debian packages in the base images | Operating system | Various, including GPL and LGPL |

Python packages (`requirements.lock`, `requirements-cloud.lock`)

| License | Packages |
|---|---|
| LGPL-3.0-only | psycopg, psycopg-binary, psycopg-pool |
| MPL-2.0 | certifi |
| Apache-2.0 | anthropic, bcrypt, opentelemetry-api |
| Apache-2.0 or BSD-3-Clause | cryptography (its wheels include OpenSSL, Apache-2.0) |
| PSF-2.0 | typing_extensions |
| BSD-3-Clause | click, httpcore, httpcore2, httpx, httpx2, idna, pycparser, starlette, uvicorn, websockets |
| MIT (or MIT/Apache-2.0, MIT-0) | annotated-doc, annotated-types, anyio, cffi, docstring_parser, fastapi, h11, jiter, pydantic, pydantic_core, PyYAML, sniffio, tree-sitter, tree-sitter-java, truststore, typing-inspection |

The optional LoRA training packages in `train/requirements.txt` are installed by you in a separate environment and are not part of any TeamCode image.

## 3. Models

Models are not included. Each user downloads them and accepts their terms.

| Model | License stated on its Hugging Face page (checked 2026-12-26) |
|---|---|
| Qwen/Qwen3.8-27B, unsloth/Qwen3.8-27B-GGUF | Apache-2.0 |
| meta-models/Muse-Glimmer-1.5-30B-GGUF | Apache-2.0 |
| mlx-community/Muse-Glimmer-1.5-30B-oQ4e | Not stated on the page. Check the original model |
| BAAI/bge-m3, gpustack/bge-m3-GGUF | MIT |
| BAAI/bge-reranker-v2-m3, gpustack/bge-reranker-v2-m3-GGUF | Apache-2.0 |

## 4. If you distribute container images or offline bundles

This repository publishes source code and the VS Code extension only. `scripts/make-bundle.sh` packs complete container images, so anyone who passes a bundle to another organization distributes the software in section 2 and must meet those licenses. In particular:

- GPL and LGPL parts (operating system packages, OpenJDK, SpotBugs, Find Security Bugs, psycopg): include the license texts and provide or offer the corresponding source code. Do not block replacing the LGPL libraries.
- MPL-2.0 and EPL-2.0 parts (certifi, JaCoCo): say where the source code is available.
- MIT, BSD and Apache-2.0 parts: keep the license texts and notices that are already inside the images.

Microsoft's Visual Studio Code, its Remote-SSH server and many Marketplace extensions have their own terms and are not part of TeamCode. Check those terms before putting such files on a TeamCode server.
