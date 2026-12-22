# TinyDecide-8B & GuardCache (Primary Model Card & README)

- **License:** Apache-2.0
- **Format:** BF16 safetensors (~16 GB); no GGUF release yet.
- **Capabilities:** Single-forward-pass JSON router for bounded classification and tool routing, paired with a deterministic `GuardCache` pattern that skips repeated model calls when state checks pass and logs a receipt.
- **Workstation note:** Team laptops have 6 GB VRAM GPUs.
