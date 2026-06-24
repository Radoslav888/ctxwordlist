#!/usr/bin/env python3
"""
ctxwordlist - Context-aware wordlist generator for AUTHORIZED security testing.

Built with AI assistance.

Idea: classic wordlist tools (crunch, cupp, cewl) either brute-force every
combination or scrape a single web page. This tool instead takes *context* about
a target (company, people, places, dates, jargon) and uses an LLM to expand that
context into a rich set of semantically relevant base words, then runs those base
words through a deterministic mutation engine (case, leetspeak, affixes) to
produce a tailored candidate list.

Design split:
    - AI layer      -> creative/semantic expansion (where LLMs shine)
    - Rule engine   -> combinatorial mutations (cheap, fast, reproducible, no tokens)

LLM backends are swappable. Default is Ollama (runs locally => $0 in API tokens
and no target data leaves your machine, which matters for sensitive engagements).
A "none" backend skips the AI entirely and just mutates the raw context words.

LEGAL / ETHICAL USE:
    Only generate wordlists for systems you own or are explicitly authorized to
    test. Password auditing and fuzzing without written authorization is illegal
    in most jurisdictions. This tool produces candidate strings only; you are
    responsible for how they are used.
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
import urllib.request
import urllib.error
from dataclasses import dataclass, field
from datetime import datetime


# --------------------------------------------------------------------------- #
# Context profile
# --------------------------------------------------------------------------- #
@dataclass
class TargetProfile:
    org: str = ""
    industry: str = ""
    location: str = ""
    products: list[str] = field(default_factory=list)
    people: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    important_years: list[int] = field(default_factory=list)
    notes: str = ""

    def seed_words(self) -> list[str]:
        words: list[str] = []
        for value in (self.org, self.industry, self.location):
            if value:
                words.extend(value.replace("-", " ").split())
        for collection in (self.products, self.people, self.keywords):
            for item in collection:
                words.extend(item.replace("-", " ").split())
        # de-dupe, drop trivially short tokens
        return sorted({w.strip() for w in words if len(w.strip()) >= 2})

    def as_prompt_context(self) -> str:
        lines = []
        if self.org:
            lines.append(f"Organization: {self.org}")
        if self.industry:
            lines.append(f"Industry: {self.industry}")
        if self.location:
            lines.append(f"Location: {self.location}")
        if self.products:
            lines.append(f"Products/brands: {', '.join(self.products)}")
        if self.people:
            lines.append(f"People of interest: {', '.join(self.people)}")
        if self.keywords:
            lines.append(f"Other keywords: {', '.join(self.keywords)}")
        if self.important_years:
            lines.append(f"Important years: {', '.join(map(str, self.important_years))}")
        if self.notes:
            lines.append(f"Notes: {self.notes}")
        return "\n".join(lines)


# --------------------------------------------------------------------------- #
# AI layer
# --------------------------------------------------------------------------- #
SYSTEM_PROMPT = (
    "You are assisting an authorized penetration tester build a password-audit "
    "wordlist. Given context about a target organization, output base words and "
    "short phrases that real people at that org might plausibly use inside "
    "passwords. Think: company terms, local sports teams, regional references, "
    "industry jargon, product names, common nicknames, and culturally relevant "
    "terms tied to the location. Output ONLY a JSON array of lowercase strings, "
    "no commentary, no markdown. Keep each item a single token or a short joined "
    "phrase (no spaces). Aim for 40-80 high-signal items."
)


def expand_with_ollama(profile: TargetProfile, model: str, host: str) -> list[str]:
    prompt = (
        f"{SYSTEM_PROMPT}\n\nTarget context:\n{profile.as_prompt_context()}\n\n"
        "JSON array:"
    )
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.8},
    }
    url = f"{host.rstrip('/')}/api/generate"
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            body = json.loads(resp.read().decode())
        return _parse_word_array(body.get("response", ""))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"[!] Ollama call failed ({exc}); falling back to seed words.",
              file=sys.stderr)
        return []


def _parse_word_array(text: str) -> list[str]:
    start, end = text.find("["), text.rfind("]")
    if start == -1 or end == -1:
        return []
    try:
        items = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return []
    out = []
    for item in items:
        if isinstance(item, str):
            token = item.strip().lower().replace(" ", "")
            if token:
                out.append(token)
    return out


def get_base_words(profile: TargetProfile, backend: str, model: str,
                   host: str) -> list[str]:
    base = set(w.lower() for w in profile.seed_words())
    if backend == "ollama":
        base.update(expand_with_ollama(profile, model, host))
    elif backend == "none":
        pass  # seeds only
    else:
        print(f"[!] Unknown backend '{backend}', using seeds only.", file=sys.stderr)
    return sorted(base)


# --------------------------------------------------------------------------- #
# Mutation engine
# --------------------------------------------------------------------------- #
LEET_MAP = {
    "a": ["4", "@"], "e": ["3"], "i": ["1", "!"], "o": ["0"],
    "s": ["5", "$"], "t": ["7"], "g": ["9"], "b": ["8"],
}


def case_variants(word: str) -> set[str]:
    return {word.lower(), word.upper(), word.capitalize()}


def leet_variants(word: str, max_subs: int) -> set[str]:
    word = word.lower()
    positions = [(i, ch) for i, ch in enumerate(word) if ch in LEET_MAP]
    positions = positions[:max_subs]
    if not positions:
        return {word}
    variants = {word}
    choices = []
    for _, ch in positions:
        choices.append([ch] + LEET_MAP[ch])
    idxs = [i for i, _ in positions]
    for combo in itertools.product(*choices):
        chars = list(word)
        for pos, repl in zip(idxs, combo):
            chars[pos] = repl
        variants.add("".join(chars))
    return variants


def affix_variants(word: str, prefixes: list[str], suffixes: list[str]) -> set[str]:
    out = {word}
    for suf in suffixes:
        out.add(word + suf)
    for pre in prefixes:
        out.add(pre + word)
    return out


def build_affixes(profile: TargetProfile, extra_years: int) -> tuple[list[str], list[str]]:
    this_year = datetime.now().year
    years = set(profile.important_years)
    for y in range(this_year - extra_years, this_year + 1):
        years.add(y)
    suffixes = ["", "!", "@", "#", "$", "1", "12", "123", "1234", "123!",
                "!@#", "01", "00", "99", "007"]
    suffixes += [str(y) for y in sorted(years)]
    suffixes += [str(y)[2:] for y in sorted(years)]  # two-digit year
    prefixes = ["", "!", "#"]
    return prefixes, sorted(set(suffixes))


def generate(base_words: list[str], profile: TargetProfile, *,
             use_leet: bool, use_case: bool, use_affix: bool,
             max_leet_subs: int, extra_years: int,
             min_len: int, max_len: int) -> list[str]:
    prefixes, suffixes = build_affixes(profile, extra_years)
    results: set[str] = set()

    for word in base_words:
        stage = {word}
        if use_case:
            stage = set().union(*(case_variants(w) for w in stage))
        if use_leet:
            stage = set().union(*(leet_variants(w, max_leet_subs) for w in stage))
        if use_affix:
            stage = set().union(*(affix_variants(w, prefixes, suffixes) for w in stage))
        results.update(stage)

    # length filter
    filtered = [w for w in results if min_len <= len(w) <= max_len]
    return sorted(filtered)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def load_profile(args) -> TargetProfile:
    if args.profile:
        with open(args.profile) as fh:
            data = json.load(fh)
        return TargetProfile(**data)
    return TargetProfile(
        org=args.org or "",
        industry=args.industry or "",
        location=args.location or "",
        products=args.products or [],
        people=args.people or [],
        keywords=args.keywords or [],
        important_years=args.years or [],
        notes=args.notes or "",
    )


def main(argv=None):
    p = argparse.ArgumentParser(
        description="Context-aware wordlist generator for AUTHORIZED testing.",
        epilog="Only use against systems you are authorized to test.",
    )
    p.add_argument("--profile", help="Path to a JSON profile file.")
    p.add_argument("--org", help="Target organization name.")
    p.add_argument("--industry")
    p.add_argument("--location")
    p.add_argument("--products", nargs="*")
    p.add_argument("--people", nargs="*")
    p.add_argument("--keywords", nargs="*")
    p.add_argument("--years", nargs="*", type=int)
    p.add_argument("--notes")

    p.add_argument("--backend", default="ollama",
                   choices=["ollama", "none"],
                   help="AI backend for semantic expansion (default: ollama).")
    p.add_argument("--model", default="llama3.2",
                   help="Ollama model name (default: llama3.2).")
    p.add_argument("--host", default="http://localhost:11434",
                   help="Ollama host URL.")

    p.add_argument("--no-leet", action="store_true")
    p.add_argument("--no-case", action="store_true")
    p.add_argument("--no-affix", action="store_true")
    p.add_argument("--max-leet-subs", type=int, default=2,
                   help="Max chars to leet-substitute per word (default: 2).")
    p.add_argument("--extra-years", type=int, default=6,
                   help="How many recent years to append (default: 6).")
    p.add_argument("--min-len", type=int, default=6)
    p.add_argument("--max-len", type=int, default=20)

    p.add_argument("-o", "--output", default="wordlist.txt")
    args = p.parse_args(argv)

    profile = load_profile(args)
    if not profile.seed_words():
        p.error("No context provided. Give --org/--keywords/etc or a --profile.")

    print("[*] Building base words...", file=sys.stderr)
    base = get_base_words(profile, args.backend, args.model, args.host)
    print(f"[*] {len(base)} base words.", file=sys.stderr)

    print("[*] Running mutation engine...", file=sys.stderr)
    words = generate(
        base, profile,
        use_leet=not args.no_leet,
        use_case=not args.no_case,
        use_affix=not args.no_affix,
        max_leet_subs=args.max_leet_subs,
        extra_years=args.extra_years,
        min_len=args.min_len,
        max_len=args.max_len,
    )

    with open(args.output, "w") as fh:
        fh.write("\n".join(words) + "\n")
    print(f"[+] Wrote {len(words):,} candidates to {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
