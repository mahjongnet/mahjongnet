"""Prints every ruleset's patterns as JSON, for tools/impossible.js."""
import json

from mahjongnet.tournaments import RULES

if __name__ == "__main__":
    print(json.dumps({key: rules.for_page(rules.Options()) for key, rules in RULES.items()}))
