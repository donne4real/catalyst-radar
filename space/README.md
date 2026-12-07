---
title: Catalyst Radar — extractor B
emoji: "📡"
colorFrom: indigo
colorTo: blue
sdk: gradio
sdk_version: 5.29.0
app_file: app.py
pinned: false
---

The second model in Catalyst Radar's ablation. It answers the same prompt as
extractor A with the same JSON contract, so the two can be compared row for
row over the same headlines.

Public endpoint: `POST /predict` with `(prompt, system)` in and the model's
reply as text out. It is a text generator and nothing more — the schema, the
guards and the event vocabulary live in the Catalyst Radar repository, so the
guards stay in one place and the two extractors are held to the same rules.

Model: `Qwen/Qwen2.5-1.5B-Instruct`, a different model family from extractor
A on purpose. The ablation asks how much the judgement depends on the model,
which only means something if the two models are not the same model.
