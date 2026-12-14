"""Offline self-check for update_decks.py."""
import datetime

from update_decks import active_decks, build, norm

NOW = datetime.datetime(2026, 12, 14, tzinfo=datetime.timezone.utc)
ids = {norm(f'Card {i}'): i for i in range(1, 30)}
cards = {i: {'id': i, 'name': f'Card {i}'} for i in range(1, 30)}
banlist = {'version': 'MD-2026-12-04', 'effectiveDate': '2026-12-04T06:00:00Z'}


def top(name, created='2026-12-10'):  # 13 cards x3 + 1 = 40 main cards, one extra card
    return {'created': created, 'deckType': {'name': name},
            'main': [{'card': {'name': f'Card {i}'}, 'amount': 3} for i in range(1, 14)]
                    + [{'card': {'name': 'Card 14'}, 'amount': 1}],
            'extra': [{'card': {'name': 'Card 20'}, 'amount': 1}]}


tops = [top(n) for n in ('Fits', 'Outdated', 'Brand New') for _ in range(3)]
active = active_decks(tops + [top('Old', '2026-09-01')] * 3, ids, {}, NOW)
assert [name for name, _ in active] == ['Brand New', 'Fits', 'Outdated']
assert active_decks(tops, ids, {1: 0}, NOW) == [], 'illegal lists are ignored'

card = lambda i, name=None: {'cardId': i, 'name': name or f'Card {i}', 'qty': 1, 'role': 'starter', 'note': 'viết tay'}
deck = lambda deck_id: {'id': deck_id, 'name': deck_id, 'contentStatus': 'in-review', 'featuredRank': 9,
                        'coreCards': [], 'techCards': [card(1)], 'extraDeck': [], 'sources': []}
guide = lambda deck_id, used: {'deckId': deck_id, 'combos': [
    {'starterCardIds': [used], 'steps': [{'cardIds': [used]}], 'endBoard': {'cardIds': []}}]}
decks = [deck('fits'), deck('outdated'), dict(deck('gone'), techCards=[card(1, 'Old Name')]), dict(deck('dead-stub'), contentStatus='stub')]
guides = [guide('fits', 1), guide('outdated', 25), guide('gone', 1)]

entries, outdated = build(active, decks, guides, cards, banlist, '2026-12-14')
by_id = {e['id']: e for e in entries}
assert [e['id'] for e in entries] == ['brand-new', 'fits', 'outdated', 'gone']
assert outdated == ['outdated'] and by_id['outdated']['techCards'] == [card(1)]
assert by_id['brand-new']['contentStatus'] == 'stub' and 'featuredRank' not in by_id['brand-new']
assert [by_id[i]['featuredRank'] for i in ('fits', 'outdated', 'gone')] == [1, 2, 3]
assert by_id['fits']['techCards'][0]['note'] == 'viết tay', 'a known card keeps its note and zone'
assert by_id['fits']['banlist']['version'] == 'MD-2026-12-04' and by_id['fits']['extraDeck']
assert by_id['gone']['techCards'] == [card(1)], 'an upstream rename is picked up'
stale = dict(entries[0], coreCards=[], techCards=[dict(card(1), note='Có trong 5% danh sách thi đấu gần đây.')])
notes = {c['note'] for c in build(active, [stale], [], cards, banlist, '2026-12-15')[0][0]['coreCards']}
assert notes == {'Có trong 100% danh sách thi đấu gần đây.'}, 'our own notes are recomputed'
# A second run with the same data changes nothing.
assert build(active, entries, guides, cards, banlist, '2027-01-01')[0] == entries
print('PASS: update_decks')
