import json
import re
import time

import ollama
import pandas as pd

MODEL = "gemma4:26b-a4b"
DEV_FILE = "PoC/dev_annotation.csv"   # text + gold codes
OUT_FILE = "PoC/results_p1.jsonl"

ROLES = ["Protagonist", "Antagonist", "Innocent", "not applicable"]
DOMAIN_NAME = {"war": "Russia-Ukraine war", "migrants": "migration"}
TAXONOMY_FILE = {"war": "taxonomy_war.txt", "migrants": "taxonomy_migration.txt"}

client = ollama.Client(timeout=300)

# sections of the B1 prompt ("# Narrative", "# Taxonomy", "# Entity labels", "# Roles"),
b1_prompt = open("PoC/prompts/b1_prompt.txt", encoding="utf-8").read()
SECTIONS = {m.group(1).strip(): m.group(2).strip()
            for m in re.finditer(r"^# (.+?)\n(.*?)(?=^# |\Z)", b1_prompt, flags=re.M | re.S)}

STEP1_TASK = """# Task
You are given one Telegram post in the {domain} domain.
Your task is to:
1. Identify the list of narratives the author of the post promotes using the provided taxonomy.
2. Select one dominant narrative, which is the main idea of the text; if the post's main claim cannot be determined, choose the first one in the text.
3. Copy an exact quote from the post that supports the dominant narrative.

# Output
- narratives: list of IDs from the taxonomy
- dominant: one ID from narratives
- quote: an exact substring of the post that supports the dominant narrative ("" if there is no narrative)"""

STEP2_TASK = """# Task
Select up to three central entities of the dominant narrative with their roles.
Return fewer entities if fewer are central; do not fill the list up to three.
If the dominant narrative is "none", still return up to 3 central entities with the role "not applicable".

# Output
- entities: up to 3 objects with "label" (normalized) and "role\""""

STEP3_TASK = """# Task
You are given one Telegram post, its dominant narrative and a quote from the post that supports it.
Write a short description (1-2 sentences) of the dominant narrative based on the quote.

# Output
- description: 1-2 sentences based on the quote"""


def call(prompt, user_text, schema):
    """One model call; returns (parsed output or None, log)."""
    t0 = time.time()
    r = client.chat(
        model=MODEL,
        messages=[{"role": "system", "content": prompt},
                  {"role": "user", "content": user_text}],
        format=schema,
        think=False,
        keep_alive="15m",
        options={"temperature": 0, "seed": 42, "num_ctx": 8192, "num_predict": 1024},
    )
    log = {"in_tokens": r.get("prompt_eval_count") or 0,
           "out_tokens": r.get("eval_count") or 0,
           "seconds": round(time.time() - t0, 2)}
    try:
        return json.loads(r["message"]["content"]), log
    except json.JSONDecodeError:
        return None, log


def run_chain(post, domain, feedback=""):
    """Steps [1]-[3]; returns the combined output (same format as B1) and the logs of all calls."""
    taxonomy = open(f"PoC/prompts/{TAXONOMY_FILE[domain]}", encoding="utf-8").read()
    labels = sorted(set(re.findall(r"^([FM]\d+\.\d+)", taxonomy, flags=re.M)) | {"Other", "none"})
    names = {line.split(" ", 1)[0]: line for line in taxonomy.splitlines() if line.strip()}
    logs = []

    # [1] narratives, dominant narrative, quote
    p1 = (STEP1_TASK.replace("{domain}", DOMAIN_NAME[domain])
          + "\n\n# Narrative\n" + SECTIONS["Narrative"]
          + "\n\n# Taxonomy\n" + SECTIONS["Taxonomy"].replace("{taxonomy}", taxonomy))
    s1 = {"type": "object",
          "properties": {"narratives": {"type": "array", "items": {"type": "string", "enum": labels}},
                         "dominant": {"type": "string", "enum": labels},
                         "quote": {"type": "string"}},
          "required": ["narratives", "dominant", "quote"]}
    out1, log = call(p1, post + feedback, s1)
    logs.append(log)
    if out1 is None:
        return None, logs
    dominant = out1["dominant"]
    dominant_text = names.get(dominant, dominant)  # full line from the taxonomy, e.g. "F2.3 ... - ..."

    # [2] entities and roles of the dominant narrative
    p2 = (STEP2_TASK
          + "\n\n# Entity labels\n" + SECTIONS["Entity labels"]
          + "\n\n# Roles\n" + SECTIONS["Roles"])
    s2 = {"type": "object",
          "properties": {"entities": {
              "type": "array", "maxItems": 3,
              "items": {"type": "object",
                        "properties": {"label": {"type": "string"},
                                       "role": {"type": "string", "enum": ROLES}},
                        "required": ["label", "role"]}}},
          "required": ["entities"]}
    out2, log = call(p2, f"Dominant narrative: {dominant_text}\n\nPost:\n{post}", s2)
    logs.append(log)
    if out2 is None:
        return None, logs

    # [3] description (skipped if there is no narrative)
    description = ""
    if dominant != "none":
        s3 = {"type": "object",
              "properties": {"description": {"type": "string"}},
              "required": ["description"]}
        out3, log = call(STEP3_TASK,
                         f"Dominant narrative: {dominant_text}\n\nQuote: {out1['quote']}\n\nPost:\n{post}", s3)
        logs.append(log)
        if out3 is None:
            return None, logs
        description = out3["description"]

    output = {**out1, "entities": out2["entities"], "description": description}
    return output, logs





def validate(output, post, labels):
    def squash(s):
        return " ".join(s.split())
        
    errors = []
    if output is None:
        return ["invalid JSON"]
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
    return errors


dev = pd.read_csv(DEV_FILE, dtype=str).fillna("")
out_file = open(OUT_FILE, "w", encoding="utf-8")

for _, g in dev.iterrows():
    mid, domain, post = g["message_id"], g["domain"], g["text"]
    taxonomy = open(f"PoC/prompts/{TAXONOMY_FILE[domain]}", encoding="utf-8").read()
    labels = set(re.findall(r"^([FM]\d+\.\d+)", taxonomy, flags=re.M)) | {"Other", "none"}

    output, logs = run_chain(post, domain)
    errors = validate(output, post, labels)
    retried = False

    if errors:
        feedback = "\n\nYour previous answer had these errors: " + "; ".join(errors) + ". Fix them."
        output, new_logs = run_chain(post, domain, feedback)
        logs += new_logs
        errors = validate(output, post, labels)
        retried = True


    log = {"calls": len(logs),
           "in_tokens": sum(x["in_tokens"] for x in logs),
           "out_tokens": sum(x["out_tokens"] for x in logs),
           "seconds": round(sum(x["seconds"] for x in logs), 2),
           "retried": retried}
    out_file.write(json.dumps({"message_id": mid, "output": output,
                               "log": log, "errors": errors}, ensure_ascii=False) + "\n")
    out_file.flush()
    print(mid, "done,", log["calls"], "calls,", log["seconds"], "s", errors or "")

out_file.close()