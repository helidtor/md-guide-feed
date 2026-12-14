"""Refresh deck lists from current tournament results. No AI, no token.

Deck lists come from Master Duel Meta, card facts from research/cardinfo.json
(run fetch_cards.py first). Vietnamese guides are never rewritten:
- a deck with a guide gets the new list only if every combo card is still in it,
- a deck type without a guide is listed as a `stub` (cards only),
- a deck that stopped being played keeps its guide and moves down.
"""
import collections, datetime, hashlib, json, pathlib, re, sys

from update_banlist import LIMIT, get, passcodes, when

ROOT = pathlib.Path(__file__).resolve().parent.parent
DAYS, MIN_LISTS, CORE_SHARE = 30, 3, 0.6
ZONES = ('coreCards', 'techCards', 'extraDeck')
SAMPLE = 'Master Duel Meta: danh sách mẫu'
AUTO_NOTE = ' danh sách thi đấu gần đây.'  # notes ending like this are ours to recompute
# Same deck, spelled differently on Master Duel Meta. Fixed on purpose: no fuzzy matching.
ALIASES = {'branded': 'branded-despia', 'heros': 'heroes', 'r-b': 'rb',
           'd-d-d': 'ddd', 'p-u-n-k': 'punk'}

norm = lambda text: re.sub(r'[^a-z0-9]', '', text.lower())
slug = lambda text: re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')


def parse_list(top, ids):
    """A Master Duel Meta list as {zone: {passcode: copies}}, or None if a card is unknown."""
    zones = {}
    for zone in ('main', 'extra'):
        cards = collections.Counter()
        for item in top.get(zone) or []:
            number = ids.get(norm(item['card']['name']))
            if number is None:
                return None
            cards[number] += item['amount']
        zones[zone] = cards
    return zones


def legal(zones, caps):
    total = zones['main'] + zones['extra']
    return (40 <= sum(zones['main'].values()) <= 60 and sum(zones['extra'].values()) <= 15
            and all(n <= caps.get(card, 3) for card, n in total.items()))


def active_decks(tops, ids, caps, now):
    """Deck types with enough recent legal lists, most played first."""
    since = (now - datetime.timedelta(days=DAYS)).strftime('%Y-%m-%d')
    groups = collections.defaultdict(list)
    for top in tops:
        if top.get('illegal') or not top.get('deckType') or top['created'][:10] < since:
            continue
        zones = parse_list(top, ids)
        if zones and legal(zones, caps):
            groups[top['deckType']['name']].append((top, zones))
    return sorted(((n, lists) for n, lists in groups.items() if len(lists) >= MIN_LISTS),
                  key=lambda item: (-len(item[1]), item[0]))


def typical(lists):
    """The real list closest to the others, and the share of lists playing each card."""
    share = collections.Counter()
    for _, zones in lists:
        share.update(set(zones['main']) | set(zones['extra']))
    share = {card: n / len(lists) for card, n in share.items()}

    def score(item):
        cards = set(item[1]['main']) | set(item[1]['extra'])
        return sum(share[card] - 0.5 for card in cards)

    return max(lists, key=score), share


def combo_cards(guide):
    used = set()
    for combo in guide['combos']:
        used.update(combo['starterCardIds'], combo.get('deckCardIds', []),
                    combo.get('extraDeckCardIds', []), combo['endBoard']['cardIds'],
                    combo['endBoard'].get('graveyardCardIds', []))
        for step in combo['steps']:
            used.update(step['cardIds'])
    return used


def stub(deck_id, name):
    return {'id': deck_id, 'name': name, 'contentLanguage': 'vi', 'aliases': [], 'format': 'master-duel',
            'archetypes': [name], 'contentStatus': 'stub', 'coreCards': [], 'techCards': [],
            'extraDeck': [], 'sources': []}


def refresh(deck, top, zones, share, cards, banlist, today):
    """The deck with the new list; unchanged cards and banlist leave it untouched."""
    entry = dict(deck)
    have = {c['cardId']: c['qty'] for z in ZONES for c in deck[z]}
    want = dict(zones['main'] + zones['extra'])
    if have != want:
        old = {c['cardId']: (z, c) for z in ZONES for c in deck[z]}
        lists = {z: [] for z in ZONES}
        for zone in ('main', 'extra'):
            for card in sorted(zones[zone], key=lambda c: (-share[c], cards[c]['name'])):
                previous_zone, previous = old.get(card, (None, {}))
                if zone == 'extra':
                    target = 'extraDeck'
                elif previous_zone in ('coreCards', 'techCards'):
                    target = previous_zone
                else:
                    target = 'coreCards' if share[card] >= CORE_SHARE else 'techCards'
                note = previous.get('note', '')
                if not note or note.endswith(AUTO_NOTE):
                    note = f'Có trong {share[card]:.0%}{AUTO_NOTE}'
                lists[target].append({
                    'cardId': card, 'name': cards[card]['name'], 'qty': zones[zone][card],
                    'role': previous.get('role') or 'tech',
                    'note': note})
        if not lists['coreCards']:  # a very varied deck type: the app shows core cards first
            lists['coreCards'], lists['techCards'] = lists['techCards'], []
        entry.update(lists, updatedAt=today)
        entry['sources'] = [s for s in deck.get('sources', []) if not s['title'].startswith(SAMPLE)] + [
            {'title': f'{SAMPLE} {deck["name"]}', 'accessed': today, 'usage': 'data',
             'url': 'https://www.masterduelmeta.com/top-decks' + (top.get('url') or '')}]
    if (deck.get('banlist') or {}).get('version') != banlist['version']:
        entry['banlist'] = {'version': banlist['version'], 'effectiveDate': banlist['effectiveDate'][:10],
                            'verifiedOn': today}
        entry['updatedAt'] = today
    return entry


def renamed(deck, cards):
    """The deck with card names as the card database spells them now."""
    return dict(deck, **{z: [dict(c, name=cards[c['cardId']]['name']) for c in deck[z]] for z in ZONES})


def build(active, decks, guides, cards, banlist, today):
    """New deck order: decks being played, then guides for the rest."""
    old = {d['id']: d for d in decks}
    written = {g['deckId']: g for g in guides}
    entries, handled, outdated = [], set(), []
    for name, lists in active:
        deck_id = ALIASES.get(slug(name), slug(name))
        if deck_id in handled:
            continue
        handled.add(deck_id)
        (top, zones), share = typical(lists)
        guide = written.get(deck_id)
        if guide and not combo_cards(guide) <= set(zones['main']) | set(zones['extra']):
            entries.append(old[deck_id])
            outdated.append(deck_id)
        else:
            entries.append(refresh(old.get(deck_id) or stub(deck_id, name),
                                   top, zones, share, cards, banlist, today))
    entries += [d for d in decks if d['id'] not in handled and d['id'] in written]

    entries = [renamed(entry, cards) for entry in entries]
    rank = 0
    for index, entry in enumerate(entries):  # only decks with a guide are ranked
        if entry['id'] in written:
            rank += 1
            entries[index] = dict(entry, featuredRank=rank)
    return entries, outdated


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    read = lambda name: json.loads((ROOT / name).read_text(encoding='utf-8-sig'))
    manifest = read('manifest.json')
    data = {key: read(entry['url']) for key, entry in manifest['files'].items()}
    now = datetime.datetime.now(datetime.timezone.utc)

    cardinfo = read('research/cardinfo.json')['data']
    cards = {c['id']: c for c in cardinfo}
    ids = {norm(c['name']): c['id'] for c in cardinfo}
    known = passcodes(cardinfo)
    banlist = max((x for x in data['banlist']['lists'] if when(x['effectiveDate']) <= now),
                  key=lambda x: when(x['effectiveDate']))
    caps = {known.get(e['cardId'], (e['cardId'],))[0]: LIMIT[e['status']] for e in banlist['entries']}

    active = active_decks(get('top-decks?limit=3000&sort=-created'), ids, caps, now)
    if len(active) < 20:  # nobody reviews the result, so a thin response publishes nothing
        sys.exit(f'Refusing to publish: only {len(active)} active deck types.')
    previous, guides = data['decks']['decks'], data['guides']['guides']
    entries, outdated = build(active, previous, guides, cards, banlist, now.strftime('%Y-%m-%d'))

    stubs = sum(e['contentStatus'] == 'stub' for e in entries)
    print(f'{len(entries)} decks ({len(entries) - stubs} with a guide, {stubs} without).')
    print(f'Kept the old list because the guide no longer fits: {", ".join(outdated) or "none"}')
    if entries == previous:
        print('Decks unchanged.')
        return

    data['decks']['decks'] = entries
    version = manifest['dataVersion'] + 1
    for item in [manifest, *data.values()]:
        item['dataVersion'] = version
    manifest['generatedAt'] = now.isoformat(timespec='seconds').replace('+00:00', 'Z')

    def write(path, value):
        (ROOT / path).write_bytes((json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))

    for key, entry in manifest['files'].items():
        write(entry['url'], data[key])
        raw = (ROOT / entry['url']).read_bytes()
        entry.update(size=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    write('manifest.json', manifest)
    print(f'dataVersion {version} written.')


if __name__ == '__main__':
    main()
