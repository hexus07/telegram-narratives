# Narratives and Entity Roles in Telegram Posts

Data collection and Proof-of-concept code for the term paper *"Application of Agentic Large Language Model Systems for Extracting Narratives and Entity Roles from Telegram Messages"* (Daniil Chuhai, Vytautas Magnus University, 2026).

The system takes one Telegram post and returns:
- narratives from a closed taxonomy (Russia–Ukraine war or migration) and the dominant one;
- up to 3 central entities with roles (Protagonist, Antagonist, Innocent, not applicable);
- a short description based on a quote from the post.

## Data collection

- Posts were scraped with [Telethon](https://github.com/LonamiWebs/Telethon) from 14 public English-language Telegram channels, covering both sides of two domains (Russia–Ukraine war, migration).
- Migration posts were filtered by keywords. War channels are thematic, so no filter was needed.
- An LLM agent (Claude Opus 5.5) pre-selected posts that contain a narrative.
- Result: 176 posts, split into 60 development and 116 test posts.

## Configurations

- **B1** (`run_b1.py`): one prompt for the whole task.
- **P1** (`run_p1.py`): three-step chain (narratives → entities and roles → description) with a code validator and one retry.

## Usage
```bash
ollama pull gemma4:26b-a4b
pip install ollama pandas
```

```bash
python run_b1.py                 # writes PoC/results_b1.jsonl
python run_p1.py                 # writes PoC/results_p1.jsonl
python eval/eval_metrics.py      # sample F1, dominant accuracy, entity P/R/F1, role accuracy
```
