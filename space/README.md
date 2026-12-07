---
title: Catalyst Radar — extractor B
emoji: "📡"
colorFrom: indigo
colorTo: blue
sdk: gradio
sdk_version: 5.29.0
python_version: "3.10"
app_file: app.py
pinned: false
---

The second model in Catalyst Radar's ablation. It answers the same prompt as
extractor A with the same JSON contract, so the two can be compared row for
row over the same headlines.

Endpoint: `POST /predict` with `(prompt, system)` in and the model's
reply as text out. It is a text generator and nothing more — the schema, the
guards and the event vocabulary live in the Catalyst Radar repository, so the
guards stay in one place and the two extractors are held to the same rules.

Model: `Qwen/Qwen2.5-7B-Instruct` by default, set by the `MODEL_ID` Space
variable, so it can be changed without a rebuild. A different model family from
extractor A on purpose: the ablation asks how much the judgement depends on
the model, which only means something if the two models are not the same model.
The default is a competent 7B model rather than a very small one — comparing a
frontier model with a tiny one would confound model family with model
capability and answer a different question.

The Space is created **private**. It is an evaluation endpoint; an open one
would let anyone call it.
