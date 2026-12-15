import json
import re
import time

import ollama
import pandas as pd

MODEL = "gemma4:26b-a4b"
DEV_FILE = "PoC/dev_annotation.csv"   # text + gold codes
OUT_FILE = "PoC/results_b1.jsonl"

ROLES = ["Protagonist", "Antagonist", "Innocent", "not applicable"]
DOMAIN_NAME = {"war": "Russia-Ukraine war", "migrants": "migration"}
TAXONOMY_FILE = {"war": "taxonomy_war.txt", "migrants": "taxonomy_migration.txt"}

client = ollama.Client(timeout=300)

dev = pd.read_csv(DEV_FILE, dtype=str).fillna("")

out_file = open(OUT_FILE, "w", encoding="utf-8")

for _, g in dev.iterrows():
    mid, domain, post = g["message_id"], g["domain"], g["text"]

    # prompt with the taxonomy of this domain
    taxonomy = open(f"PoC/prompts/{TAXONOMY_FILE[domain]}", encoding="utf-8").read()
    prompt = open("PoC/prompts/b1_prompt.txt", encoding="utf-8").read()
    prompt = prompt.replace("{taxonomy}", taxonomy).replace("{domain}", DOMAIN_NAME[domain])
    labels = sorted(set(re.findall(r"^([FM]\d+\.\d+)", taxonomy, flags=re.M)) | {"Other", "none"})

    schema = {
        "type": "object",
        "properties": {
            "narratives": {"type": "array", "items": {"type": "string", "enum": labels}},
            "dominant": {"type": "string", "enum": labels},
            "quote": {"type": "string"},
            "entities": {
                "type": "array",
                "maxItems": 3,
                "items": {
                    "type": "object",
                    "properties": {
                        "label": {"type": "string"},
                        "role": {"type": "string", "enum": ROLES},
                    },
                    "required": ["label", "role"],
                },
            },
            "description": {"type": "string"},
        },
        "required": ["narratives", "dominant", "quote", "entities", "description"],
    }

    # model call
    t0 = time.time()
    r = client.chat(
        model=MODEL,
        messages=[{"role": "system", "content": prompt},
                  {"role": "user", "content": post}],
        format=schema,
        think=False,
        keep_alive="15m",
        options={"temperature": 0, "seed": 42, "num_ctx": 8192, "num_predict": 1024},
    )
    log = {"in_tokens": r.get("prompt_eval_count"),
           "out_tokens": r.get("eval_count"),
           "seconds": round(time.time() - t0, 2)}

    # validation

    def squash(s):
        return " ".join(s.split())
    errors = []
    try:
        output = json.loads(r["message"]["content"])
    except json.JSONDecodeError:
        output = None
        errors.append("invalid JSON")

    if output:
        if not set(output["narratives"]) <= set(labels):
            errors.append("narrative label outside taxonomy")
        if len(output["entities"]) > 3:
            errors.append("more than 3 entities")
        if any(e["role"] not in ROLES for e in output["entities"]):
            errors.append("invalid role")
        if output["dominant"] not in output["narratives"]:
            errors.append("dominant narrative not among narratives")
        if "none" in output["narratives"] and len(output["narratives"]) > 1:
            errors.append("'none' combined with other narratives")
        if output["dominant"] != "none" and squash(output["quote"]) not in squash(post):
            errors.append("quote is not a substring of the post")

    out_file.write(json.dumps({"message_id": mid, "output": output,
                               "log": log, "errors": errors}, ensure_ascii=False) + "\n")
    out_file.flush()
    print(mid, "done,", log["seconds"], "s", errors or "")

out_file.close()