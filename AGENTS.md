# Radius 1225 Studio development

- Preserve the v0.4 tag and keep original research files immutable. The parent workspace contains private codeplugs and proprietary RSS material. Only Studio source, synthetic fixtures and GPL upstream sources belong in this repository.
- Verify codeplug and programming changes against controlled archives, disassembly and reproducible tests. Record evidence in CODEPLUG.md or PROTOCOL.md and update STATUS.md and FEATURE_PARITY.md with supported layouts and open questions.
- Use the observed serial sequence and stop on an unexpected response. Every physical write needs explicit user authorization, a complete fresh backup, exact model and identity validation, band validation, a review of intended changes and independent readback. Keep factory calibration and unknown fields intact. Leave PTT, alignment and firmware work out of scope.
- Run the automated suite and the applicable private-archive verification before using hardware. Describe simulated results and actual hardware results separately.
- Keep GPL-3.0-only notices and the included upstream source under original/. Use the packaging scripts to stage runtime files.
