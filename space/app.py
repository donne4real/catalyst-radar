"""Extractor B — a small instruct model on Hugging Face ZeroGPU.

The Space takes one prompt and returns the model's reply as text. That is the
whole contract: the schema, the prompts and the guards all live in the
Catalyst Radar repository, so this file only has to be a reliable text
generator that speaks the same JSON contract as extractor A.

**The model is placed on CUDA at module level.** ZeroGPU only has a real GPU
inside a `@spaces.GPU` call, but it runs PyTorch in a CUDA emulation mode
outside one, so a model can be moved to the device at import time and the
transfer is optimised for that. Loading the model *inside* the decorated
function is the slow path: it spends the quota on moving weights rather than
on answering.

**The system prompt arrives as its own argument** so the model gets a real
system role, the same one extractor A gets. Nothing is added or removed here:
if this Space nudged the model toward JSON, the ablation would be measuring the
nudge rather than the model.

**The endpoint is declared as `predict`, not `/predict`.** Gradio stores the
name verbatim and the client asks for `"/" + name`, so a leading slash here
would make the client look for `//predict` and find nothing.

**The model is a Space variable, not a constant.** The pilot run measures how
long a headline takes and how often the model answers with usable JSON, and
the sample size and the model are then chosen from that measurement rather
than from an estimate. A Space variable changes without a rebuild.

**The default is a 7B model, not a 1.5B one.** The ablation asks whether the
judgement depends on the model. Comparing a frontier model with a very small
one would answer a different question — "are small models worse" — and would
confound model family with model capability. Two competent models that
disagree is a finding about the task; a weak model that disagrees is a
finding about the weak model.
"""
import os

import gradio as gr
import spaces
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

MODEL_ID = os.environ.get("MODEL_ID", "Qwen/Qwen2.5-7B-Instruct")
MAX_NEW_TOKENS = int(os.environ.get("MAX_NEW_TOKENS", "400"))

tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
model = AutoModelForCausalLM.from_pretrained(MODEL_ID, torch_dtype=torch.float16)
model = model.to("cuda")


@spaces.GPU(duration=60)
def predict(prompt: str, system: str = "") -> str:
    """Answer one prompt with the model's own text."""
    messages = []
    if system.strip():
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    text = tokenizer.apply_chat_template(
        messages, tokenize=False, add_generation_prompt=True
    )
    inputs = tokenizer(text, return_tensors="pt").to("cuda")
    outputs = model.generate(
        **inputs,
        max_new_tokens=MAX_NEW_TOKENS,
        do_sample=False,
        pad_token_id=tokenizer.eos_token_id,
    )
    # Only the newly generated tokens — the prompt is not part of the answer.
    reply = outputs[0][inputs["input_ids"].shape[-1]:]
    return tokenizer.decode(reply, skip_special_tokens=True).strip()


with gr.Blocks() as demo:
    gr.Markdown(
        "# Catalyst Radar — extractor B\n\n"
        "A small open model answering the same prompt as extractor A. "
        "The reply is returned verbatim; the JSON contract is checked by the "
        "guards in the Catalyst Radar repository, not here."
    )
    system_box = gr.Textbox(label="System prompt", lines=3)
    prompt_box = gr.Textbox(label="Prompt", lines=12)
    output_box = gr.Textbox(label="Model reply", lines=12)
    gr.Button("Extract").click(
        fn=predict,
        inputs=[prompt_box, system_box],
        outputs=output_box,
        api_name="predict",
    )

demo.queue().launch()
