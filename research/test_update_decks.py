"""Offline self-check for update_decks.py."""
import datetime

from update_decks import (AUTHOR, active_decks, build_entry, build_guide, legal, norm, schema,
                          still_valid, typical)

NOW = datetime.datetime(2026, 12, 14, tzinfo=datetime.timezone.utc)
ids = {norm(f'Card {i}'): i for i in range(1, 30)}
cards = {i: {'id': i, 'name': f'Card {i}'} for i in range(1, 30)}
# 13 cards x3 + 1 = 40 main cards, one extra card.
deck = lambda flex, created='2026-12-10': {
    'created': created, 'deckType': {'name': 'Test Deck'},
    'main': [{'card': {'name': f'Card {i}'}, 'amount': 3} for i in range(1, 14)]
            + [{'card': {'name': f'Card {flex}'}, 'amount': 1}],
    'extra': [{'card': {'name': 'Card 20'}, 'amount': 1}]}

tops = [deck(14), deck(14), deck(15), deck(16, '2026-09-01')]
(name, lists), = active_decks(tops, ids, {}, NOW)
assert name == 'Test Deck' and len(lists) == 3, 'old lists are ignored'
assert active_decks(tops, ids, {1: 0}, NOW) == [], 'illegal lists are ignored'
(_, zones), share = typical(lists)
assert 14 in zones['main'] and legal(zones, {}) and share[1] == 1

written = {
    'summary': 's', 'strengths': ['a'], 'weaknesses': ['b'],
    'playstyle': {'overview': 'o', 'goingFirst': 'f', 'goingSecond': 's', 'tips': ['t']},
    'combos': [{'title': 't', 'turn': 'going-first', 'difficulty': 'beginner', 'summary': 's',
                'starterCards': ['Card 1'], 'usesNormalSummon': True,
                'steps': [{'text': 'x', 'cards': ['Card 1', 'Card 20'], 'action': 'search'}],
                'endBoard': {'cards': ['Card 20'], 'text': 'e', 'interruptions': []},
                'chokePoints': [{'atStep': 9, 'cards': [], 'text': 'out of range'}]}]}
guide = build_guide('test-deck', written, ids, zones, {})
combo = guide['combos'][0]
assert combo['deckCardIds'] == [1] and combo['extraDeckCardIds'] == [20] and combo['chokePoints'] == []
try:
    build_guide('test-deck', written, ids, zones, {20: 0})
    raise SystemExit('a forbidden combo card must be rejected')
except AssertionError:
    pass

pool = set(zones['main']) | set(zones['extra'])
assert still_valid(guide, pool, {}) and not still_valid(guide, pool - {20}, {})
assert not still_valid(dict(guide, author={'name': 'someone else'}), pool, {})
assert guide['author'] == AUTHOR

entry = build_entry('test-deck', name, 1, zones, share, cards, {1: ('starter', 'n')}, {})
assert sum(c['qty'] for c in entry['coreCards'] + entry['techCards']) == 40
assert entry['coreCards'][0]['note'] and all(c['note'] for c in entry['techCards'])
assert schema({'Card 1'})['$defs']['card']['enum'] == ['Card 1']
print('PASS: update_decks')
