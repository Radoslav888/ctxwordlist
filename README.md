# ctxwordlist

**Context-aware wordlist generator for authorized security testing.**
*Built with AI assistance.*

Most wordlist tools either brute-force every combination (`crunch`) or scrape a
single web page (`cewl`). `ctxwordlist` is different: you give it **context**
about a target and it produces a **tailored** candidate list — the kind a human
attacker would actually try.

```
10 seed words  ->  ~2,000 candidates   (no AI, pure rule engine)
48 base words  ->  ~9,200 candidates   (AI-expanded context)
```

The win isn't volume — it's *relevance*. For an Austin coffee roaster the AI
layer surfaces things a context-blind tool never could: the local UT slogan,
nearby suburbs, coffee gear (`chem3x01`, `4r@bica1998`), and industry jargon.

---

## How it works

Two layers, deliberately split:

| Layer | Job | Why |
|-------|-----|-----|
| **AI (LLM)** | Expand sparse context into rich, relevant base words | Creative/semantic work where LLMs excel |
| **Rule engine** | Combinatorial mutations: case, leetspeak, year/symbol affixes | Deterministic, fast, reproducible, **zero token cost** |

The LLM does the *thinking*; plain Python does the *exploding*.

## Cost & privacy

Default backend is **Ollama**, running a model locally:

- **$0 in API tokens**
- target context **never leaves your machine** — matters for real engagements
- `--backend none` skips AI entirely (fully offline, no dependencies)

The backend is swappable, so the same tool scales from a free local model to a
hosted API if you ever want it to.

## Requirements

- Python 3.9+ (standard library only — no `pip install` needed)
- *(optional)* [Ollama](https://ollama.com) for the AI layer: `ollama pull llama3.2`

## Usage

```bash
# With local AI
python3 ctxwordlist.py --profile example_profile.json -o wordlist.txt

# No AI — pure mutation engine, fully offline
python3 ctxwordlist.py --backend none \
    --org "Northwind Coffee" --location "Austin" \
    --keywords barista espresso --years 1998 2015 \
    -o wordlist.txt

# Tune the engine
python3 ctxwordlist.py --profile example_profile.json \
    --max-leet-subs 3 --extra-years 10 --min-len 8 --max-len 20
```

## Authorized use only

This tool outputs candidate strings. Generating or using wordlists against
systems you do not own or lack **written authorization** to test is illegal in
most jurisdictions. Use it only within the scope of a sanctioned engagement.

## Roadmap

- [ ] Keyspace estimator (preview list size before generating)
- [ ] Web interface for live demos

