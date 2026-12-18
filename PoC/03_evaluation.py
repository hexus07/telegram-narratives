
import csv
import json

GOLD_FILE = "PoC/dev_annotation.csv"   # text + gold codes
RESULTS_FILE1 = "PoC/results/results_b1.jsonl"
RESULTS_FILE2 = "PoC/results/results_p1.jsonl"


def split(cell):
    """'F2.2|F2.1' -> {'F2.2', 'F2.1'}"""
    return {x.strip() for x in cell.split("|") if x.strip()}


def entities(items):
    """['Ukraine-gov:Antagonist', ...] -> {'ukraine-gov': 'Antagonist', ...}"""
    out = {}
    for item in items:
        label, role = item.rsplit(":", 1)
        out[label.strip().lower()] = role.strip()
    return out



def evaluate(gold_file=GOLD_FILE, results_file=RESULTS_FILE1, name="P1"):
    print(f"Evaluating {name} results...")
    # read gold
    gold = {}
    with open(gold_file, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            gold[row["message_id"]] = {
                "narratives": split(row["narratives"]),
                "dominant": row["dominant"].strip(),
                "entities": entities(split(row["entities"])),
            }

    # read model results
    results = {}
    with open(results_file, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            results[str(r["message_id"])] = r

    # compare
    n = valid = dominant_ok = 0
    f1_sum = 0.0
    tp = fp = fn = 0
    roles_ok = roles_total = 0

    for mid, g in gold.items():
        if mid not in results:
            continue
        n += 1
        r = results[mid]
        out = r["output"]
        if not r["errors"]:
            valid += 1
        if out is None:
            continue

        # narratives: sample F1 for this post
        pred = set(out["narratives"])
        hit = len(pred & g["narratives"])
        p = hit / len(pred) if pred else 0
        rec = hit / len(g["narratives"]) if g["narratives"] else 0
        f1_sum += 2 * p * rec / (p + rec) if p + rec else 0

        # dominant narrative
        if out["dominant"] == g["dominant"]:
            dominant_ok += 1

        # entities and roles
        pred_ent = {e["label"].strip().lower(): e["role"] for e in out["entities"]}
        matched = set(pred_ent) & set(g["entities"])
        tp += len(matched)
        fp += len(set(pred_ent) - matched)
        fn += len(set(g["entities"]) - matched)
        for e in matched:
            roles_total += 1
            if pred_ent[e] == g["entities"][e]:
                roles_ok += 1

    ent_p = tp / (tp + fp) if tp + fp else 0
    ent_r = tp / (tp + fn) if tp + fn else 0
    ent_f1 = 2 * ent_p * ent_r / (ent_p + ent_r) if ent_p + ent_r else 0

    print(f"Posts evaluated:          {n}")
    print(f"Valid outputs:            {valid / n:.3f}")
    print(f"Sample F1 (narratives):   {f1_sum / n:.3f}")
    print(f"Dominant accuracy:        {dominant_ok / n:.3f}")
    print(f"Entity P / R / F1:        {ent_p:.3f} / {ent_r:.3f} / {ent_f1:.3f}")
    print(f"Role accuracy (matched):  {roles_ok / roles_total:.3f}" if roles_total else "Role accuracy: no matched entities")

evaluate(GOLD_FILE, RESULTS_FILE1, name="B1")
evaluate(GOLD_FILE, RESULTS_FILE2, name="P1")


import json

for name in ["b1", "p1"]:
    rows = [json.loads(l) for l in open(f"PoC/results/results_{name}.jsonl", encoding="utf-8")]
    n = len(rows)
    calls = sum(r["log"].get("calls", 1) for r in rows) / n
    tin = sum(r["log"]["in_tokens"] for r in rows) / n
    tout = sum(r["log"]["out_tokens"] for r in rows) / n
    sec = sum(r["log"]["seconds"] for r in rows) / n
    retried = sum(r["log"].get("retried", False) for r in rows)
    print(f"{name.upper()}: {calls:.2f} calls, {tin:.0f} in + {tout:.0f} out tokens, "
          f"{sec:.1f} s per post, retried {retried}")