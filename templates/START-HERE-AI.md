# Working with Studio

Read project.json for context. Keep IDs, anchor order, image bindings and approval history. Use .agents/skills/visual-novel-illustrator/SKILL.md for visual guidance.

- Edit scenes/<frame>/prompt.md as UTF-8 text.
- In scenes/<frame>/scene.json edit notes or the existing plan.brief (otherwise brief). Editable text fields are instant, framing, camera, lighting, focal and positions.
- In references/<asset>.json edit notes or prompt.text only. Keep other fields intact.
- Add a new take as a uniquely named PNG, JPEG or WebP in scenes/<frame>/takes/. Use letters, numbers, dots, underscores and hyphens, beginning with a letter or number. Do not write a receipt or edit existing takes.
- Keep text files within 256 KiB and images within 25 MB and 40 megapixels. Never use links. Wait for Studio review before further edits.
