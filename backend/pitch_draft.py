"""Owner-review pitch admission and disclosure of incomplete work."""
import json
import re

from pitch_pdf import SECTION_TITLES, SUMMARY_KEYS


def recover_sections(text):
    """Recover only independently parseable sections from a truncated native result."""
    if not isinstance(text, str) or len(text) > 100_000:
        raise ValueError('Pitch draft is missing or too large to recover')
    marker = re.search(r'(?m)^\s*"sections"\s*:\s*\[', text)
    if not marker:
        raise ValueError('Truncated pitch did not contain a recoverable sections array')
    decoder = json.JSONDecoder()
    sections = []
    tail = text[marker.end():]
    for match in re.finditer(r'(?m)^\s*\{\s*"title"\s*:', tail):
        try:
            section, _ = decoder.raw_decode(tail, match.start() + len(match[0]) - len(match[0].lstrip()))
        except ValueError:
            continue
        sections.append(section)
    try:
        metadata = json.loads(text[:marker.start()].rstrip().removesuffix(',') + '}')
    except ValueError:
        metadata = {}
    metadata['report'] = 'Recovered pitch draft from the saved worker output.'
    metadata['sections'] = sections
    return metadata


def prepare_pitch(data, job, result, recovered):
    sections = result.get('sections')
    if not isinstance(sections, list):
        raise ValueError('Pitch needs a list of handoff sections')
    def heading(title):
        return re.sub(r'[^a-z0-9]', '', str(title).casefold())
    expected = {heading(title): title for title in SECTION_TITLES}
    found = {}
    for section in sections:
        if not isinstance(section, dict):
            continue
        title = expected.get(heading(section.get('title')))
        body = section.get('body')
        if title and title not in found and isinstance(body, str) and 100 <= len(body.strip()) <= 100_000:
            found[title] = {'title': title, 'body': body.strip()}
    minimum = (len(SECTION_TITLES) + 1) // 2
    if len(found) < minimum:
        raise ValueError(f'Pitch needs at least {minimum} usable sections for owner review')

    problems = []
    missing = [title for title in SECTION_TITLES if title not in found]
    if missing:
        problems.append('Missing or incomplete sections: ' + ', '.join(missing) + '.')
    if recovered:
        problems.append('The worker output was truncated. This draft contains the recoverable sections and requires further verification.')
    model_risks = result.get('unresolved_risks')
    if isinstance(model_risks, list):
        problems.extend(r.strip() for r in model_risks if isinstance(r, str) and r.strip())
    saved = {
        entry['stage']: entry['result'] for entry in data['jobs']
        if entry.get('idea_id') == job.get('idea_id') and entry.get('round') == job['round']
        and entry.get('status') == 'completed' and isinstance(entry.get('result'), dict)
    }
    critic, revision, final = (saved.get(stage, {}) for stage in ('critic', 'revision', 'final'))
    if final:
        unresolved = set(final.get('unresolved_ids', []))
        if final.get('decision') != 'advance':
            problems.append('Independent reviewer recommendation: ' + str(final.get('decision')) + '. ' + final.get('decision_rationale', final.get('report', '')))
    else:
        unresolved = {r['objection_id'] for r in revision.get('responses', []) if r['status'] == 'unresolved'}
    objections = [*critic.get('objections', []), *final.get('objections', [])]
    for objection in objections:
        if objection['id'] in unresolved:
            problems.append(f"{objection['id']} ({objection['severity']}): {objection['problem']} Verify or address: {objection['required_fix']}")
    for conflict in revision.get('cross_stream_conflicts', []):
        if isinstance(conflict, str) and conflict.strip():
            problems.append(conflict.strip())

    cover = result.get('summary')
    cover = cover if isinstance(cover, dict) else {}
    cover = {
        key: cover[key].strip()[:240] if isinstance(cover.get(key), str) and cover[key].strip() else 'Not supplied in this draft.'
        for key in SUMMARY_KEYS
    }
    recommendation = result.get('recommendation')
    if recommendation not in ('proceed', 'investigate', 'stop') or (problems and recommendation == 'proceed'):
        recommendation = 'investigate'
    if recovered or missing:
        title_prefix = 'Draft — '
    else:
        title_prefix = ''
    if problems:
        cover['decision'] = f'{recommendation.capitalize()}. See Problems and Open Questions. Owner approval required.'
    title = result.get('business_name')
    if not isinstance(title, str) or not title.strip():
        title = next((i['name'] for i in data['ideas'] if i['id'] == job.get('idea_id')), 'Idea draft')
    problem_body = '\n\n'.join(dict.fromkeys(problems)) or 'No unresolved problems were supplied in the saved review or pitch. Owner review is required.'
    result.update(
        business_name=(title_prefix + title.strip())[:120],
        summary=cover,
        recommendation=recommendation,
        unresolved_risks=list(dict.fromkeys(problems)),
        sections=[{'title': 'Problems and Open Questions', 'body': problem_body}, *[found[k] for k in SECTION_TITLES if k in found]],
    )
    return result
