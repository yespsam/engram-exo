"""Recover executed words and button responses from the Evans–Herron release."""
import re
import xml.etree.ElementTree as ET

import olefile


def string_fields(stream):
    # The two E-Prime streams store length-prefixed UTF-16 strings.
    for match in re.finditer(b'\xff\xfe\xff', stream):
        start = match.end()
        length = stream[start]
        start += 1
        if length == 255:
            length = int.from_bytes(stream[start:start + 2], 'little')
            start += 2
        end = start + 2 * length
        if end > len(stream):
            raise ValueError("E-Prime string extends past end of stream")
        yield match.start(), end, stream[start:end].decode('utf-16-le')


def descriptors(stream):
    groups = []
    last = -1
    for start, end, text in string_fields(stream):
        if start != last:
            groups.append([])
        groups[-1].append(text)
        last = end
    return [g for g in groups if g and g[0] == 'Procedure']


def program(path):
    raw = path.read_bytes()
    start = raw.index('<Experiment '.encode('utf-16-le'))
    close = '</Experiment>'.encode('utf-16-le')
    end = raw.index(close, start) + len(close)
    root = ET.fromstring(raw[start:end].decode('utf-16-le'))
    return {k.findtext('Name'): k.find('ObjectData') for k in root.iter('StudioItem')}


def list_entries(obj):
    names = [a.findtext('Name') for a in obj.find('Attributes')]
    rows = [level.text.split('\t') for level in obj.findall('Levels/Level')]
    if any(len(row) != len(names) for row in rows):
        raise ValueError('Unrecognized task-list layout')
    return [dict(zip(names, row)) for row in rows]


def executed_rows(fields, schema, name):
    position = schema.index('Running')
    for i, value in enumerate(fields):
        if value == name and i >= position:
            row = dict(zip(schema, fields[i-position:i-position+len(schema)]))
            if row['Running'] != name:
                raise ValueError('Behavioral file does not match its schema')
            yield row


def read_trials(experiment, behavior):
    objects = program(experiment)
    with olefile.OleFileIO(behavior) as archive:
        schemas = descriptors(archive.openstream('stream_recordformat').read())
        values = [s for _, _, s in string_fields(archive.openstream(['1', 'stream_data']).read())]

    def runlist(name):
        schema, = [s for s in schemas if name in s and 'Running' in s]
        entries = list_entries(objects[name])
        rows = list(executed_rows(values, schema, name))
        indices = [int(row[name]) - 1 for row in rows]
        if sorted(indices) != list(range(len(entries))):
            raise ValueError(f'{name}: executed levels do not match the programmed list')
        return [(row, entries[i]) for row, i in zip(rows, indices)]

    trigger_code = objects['Triggers'].findtext('Code')
    for name, code in [('Cue1', 1), ('Stimuli1', 2)]:
        if f'{name}.OnsetSignalData = {code}' not in trigger_code.splitlines():
            raise ValueError('Trigger definition changed')
    if (objects['Stimuli1'].findtext('X') != 'center' or
            objects['Fixation9'].findtext('Duration') != '2000'):
        raise ValueError('Unexpected retrieval display or interval')

    trials = []
    for block in range(1, 6):
        learned = {}
        for k in range(4 * block - 3, 4 * block + 1):
            for _, entry in runlist(f'StudyList{k}'):
                displays = [objects[x.text] for x in objects[entry['Procedure']].iter('Item')]
                stimuli = [d for d in displays if d.findtext('Text') == '[stimuli]']
                if len(stimuli) != 1 or stimuli[0].findtext('X').lower() != '[position]':
                    raise ValueError('Study location is not a horizontal coordinate')
                word = entry['Stimuli']
                if word in learned or entry['Position'] not in ('37%', '63%'):
                    raise ValueError('Ambiguous encoding position')
                learned[word] = int(entry['Position'] == '63%')
        instruction = objects[f'TestStart{block}'].findtext('Text')
        mapping = re.search(r'Cue\s+([OX])\s*:\s*(\d)\s*-\s*left\s+(\d)\s*-\s*right\s+(\d)\s*-\s*new', instruction, re.I)
        if not mapping:
            raise ValueError('Missing spatial response instructions')
        cue, left, right, new = mapping.groups()
        buttons = {left: 0, right: 1, new: -1, '': -1}
        coded_side = {}
        for script in ('LocationOldSwitch', 'LocationOldStay'):
            statements = objects[script].findtext('Code')
            for stimulus, button, outcome in re.findall(
                r'GetAttrib\s*\("Code"\)\s*=\s*(\d+)\s+And Testresponse.RESP\s*=\s*(\d+)'
                r'\s+Then Testresponse.ACC\s*=\s*(\d+)', statements, re.I
            ):
                if int(outcome) in (6, 16):
                    coded_side[int(stimulus)] = buttons[button]
        for row, entry in runlist(f'TestList{block}'):
            for key in ('Procedure', 'Stimuli', 'Position', 'Code', 'Cue', 'CueType'):
                if row[key] != entry[key]:
                    raise ValueError(f'Logged {key} differs from programmed item')
            sequence = [x.text for x in objects[row['Procedure']].iter('Item')]
            if sequence[:4] != ['Cue1', 'Fixation9', 'Stimuli1', 'Testresponse']:
                raise ValueError('Retrieval trigger/response order changed')
            if row['Position'] != '50%':
                raise ValueError('Noncentral retrieval stimulus')
            location = row['Cue'].upper() == cue.upper()
            target = learned.get(row['Stimuli']) if location else None
            answer = buttons.get(row['Testresponse.RESP']) if location else None
            if location and answer is None:
                raise ValueError('Unrecognized location response')
            code = int(row['Testresponse.ACC'])
            scoring_side = coded_side.get(int(row['Code']))
            consistent = target == scoring_side if location else True
            if location and scoring_side is not None:
                expected = 6 if answer == scoring_side else 8 if answer == -1 else 7
                if code % 10 != expected:
                    raise ValueError('Key mapping and logged outcome disagree')
            trials.append(dict(target=target, answer=answer, rt=int(row['Testresponse.RT']),
                               block=block, outcome=code, consistent=consistent))
    if len(trials) != 480:
        raise ValueError('Unexpected number of experimental word trials')
    return trials
