# Open Code Review reviewer seat

`change-harness.yaml` is an example reviewer seat for
[Alibaba Open Code Review](https://github.com/alibaba/open-code-review). It is
advisory only.

- The command is invoked through `CommandReviewerAdapter`; `{base}`, `{head}`,
  `{sarif}`, and the other placeholders are filled by the adapter.
- Replace the command with the OCR CLI/release you actually pin. Do not put an
  LLM API key in a PR-triggered workflow; use a protected `admission`
  environment or a self-hosted model.
- OCR findings are evidence, never approval. `can_sign()` is false unless a
  mode A wrapper or mode C external KMS/HSM supplies a content signature.
- The same adapter accepts JSON findings or SARIF; see
  `spec/integrations/open-code-review/`.
