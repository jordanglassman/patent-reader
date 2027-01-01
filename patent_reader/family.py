"""Exact US editions explicitly listed in the saved Google Patents record."""
from collections import defaultdict
import re

from lxml import html

from .sources import identifier


RELATIONS = {
    'Continuation': 'Continuation',
    'Continuation-In-Part': 'Continuation-in-part',
    'Division': 'Divisional',
    'Divisional': 'Divisional',
}


def field(node: html.HtmlElement, name: str) -> str:
    fields = node.xpath('.//*[@itemprop=$name]', name=name)
    return fields[0].text_content().strip() if len(fields) == 1 else ''


def supported(value: str) -> bool:
    if not re.fullmatch(r'US(?:[0-9]{11}A[19]|[0-9]{1,8}(?:A|B[12]))', value):
        return False
    try:
        return identifier(value) == value
    except ValueError:
        return False


def stated_continuation(root: html.HtmlElement) -> str:
    """Only an explicit, single direct continuation in the opening paragraph."""
    opening = root.xpath('(//ul[@class="description"]//div[@class="description-line"])[1]')
    if not opening:
        return ''
    text = ' '.join(opening[0].text_content().split())
    match = re.match(
        r'This application is a continuation of (?:and claims priority to )?'
        r'U\.S\. (?:Ser\.|(?:Patent )?Application(?: Ser\.)?) No\. '
        r'([0-9]{2}/[0-9]{3},[0-9]{3})\b', text, re.I)
    if not match or len(re.findall(r'[0-9]{2}/[0-9]{3},[0-9]{3}', text)) != 1:
        return ''
    return 'US' + match[1]


def publications(data: bytes, edition: str) -> dict:
    root = html.fromstring(data, parser=html.HTMLParser(encoding='utf-8', no_network=True))
    ids = root.xpath('//dd[@itemprop="publicationNumber"]')
    if len(ids) != 1 or ids[0].text_content().strip() != edition:
        raise ValueError('Edition mismatch')
    own = root.xpath('//dd[@itemprop="applicationNumber"]')
    serial = own[0].text_content().strip() if len(own) == 1 else ''
    candidates: dict[str, set[tuple[str, str, str]]] = defaultdict(set)
    incomplete = False
    # Never derive a publication from a serial number, dates, priority or citations.
    for group, path in [
        ('edition', '//dd[@itemprop="directAssociations"]'),
        ('parent', '//tr[@itemprop="parentApps"]'),
        ('child', '//tr[@itemprop="childApps"]'),
        ('family', '//section[@itemprop="family"]//tr[@itemprop="applications"]'),
    ]:
        for row in root.xpath(path):
            name = 'publicationNumber' if group == 'edition' else 'representativePublication'
            target = field(row, name)
            if target == edition:
                continue
            if not supported(target):
                incomplete = True
                continue
            link = row.xpath('.//*[@itemprop=$name]/ancestor::a[1]/@href', name=name)
            if link != [f'/patent/{target}/en']:
                incomplete = True
                continue
            application = serial if group == 'edition' else field(row, 'applicationNumber')
            if not re.fullmatch(r'US[0-9]{2}/[0-9]{3},[0-9]{3}', application):
                incomplete = True
                continue
            relation = ''
            if group in ('parent', 'child'):
                relation = RELATIONS.get(field(row, 'relationType'), '')
                if not relation or application == serial:
                    incomplete = True
                    continue
            if group == 'family' and application == serial:
                group_name = 'edition'
            else:
                group_name = group
            candidates[target].add((group_name, application, relation))
    links = []
    for target, rows in candidates.items():
        specific = {row for row in rows if row[0] != 'family'} or rows
        if len(specific) != 1 or len({row[1] for row in rows}) != 1:
            incomplete = True
            continue
        group, application, relation = next(iter(specific))
        links.append(dict(edition=target, group=group, application=application, relation=relation))
    result = dict(links=links, incomplete=incomplete)
    parents = [item for item in links if item['group'] == 'parent']
    if len(parents) != 1 or parents[0]['relation'] != 'Continuation':
        return result
    stated = stated_continuation(root)
    if not stated or stated in (serial, parents[0]['application']):
        return result

    # A conflicting parent row cannot establish the destination. Preserve the
    # warning even if two separate source tables corroborate the stated serial.
    links.remove(parents[0])
    result.update(parentConflict=True, incomplete=True)
    matches = [item for item in links if item['application'] == stated]
    if len(matches) == 1 and matches[0]['group'] == 'family' and not incomplete:
        target = matches[0]['edition']
        priority = [row for row in root.xpath('//tr[@itemprop="appsClaimingPriority"]')
                    if field(row, 'applicationNumber') == stated]
        if (len(priority) == 1 and field(priority[0], 'representativePublication') == target
                and priority[0].xpath('.//*[@itemprop="representativePublication"]/ancestor::a[1]/@href')
                == [f'/patent/{target}/en']):
            matches[0].update(group='parent', relation='Continuation')
    return result
