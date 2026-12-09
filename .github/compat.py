"""Tableau « Supported devices » du README -> compat.json pour la recherche du site (lancé au déploiement)."""
import json, re, sys

readme, out = sys.argv[1], sys.argv[2]
text = open(readme, encoding='utf-8').read().split('## Supported devices', 1)[1].split('\n## ', 1)[0]
plain = lambda c: re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', c).replace('**', '').strip()
rows = [[plain(c) for c in line.strip().strip('|').split('|')][:2] for line in text.splitlines()
        if line.startswith('|') and not line.startswith('|---') and not line.startswith('| Family')]
assert len(rows) > 20, 'Supported devices table not found'
json.dump(rows, open(out, 'w', encoding='utf-8'), ensure_ascii=False)
print(len(rows), 'rows')
