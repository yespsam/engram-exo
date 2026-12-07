"""Count repeated PAL runs and word forms in public study materials, without inferring trial eligibility."""
import argparse
from collections import Counter
import hashlib
import json
from math import comb
from pathlib import Path
import unicodedata
from xml.etree import ElementTree

ARTICLE_DOI = "10.1038/s41597-025-05222-2"
DATA_DOI = "10.25493/4FZH-ZCG"


def run_counts(article):
    xml = ElementTree.parse(article)
    if xml.findtext(".//article-meta/article-id[@pub-id-type='doi']") != ARTICLE_DOI:
        raise ValueError("Wrong data descriptor")
    table = xml.find(".//table-wrap[@id='Tab2']/table")
    rows = [["".join(cell.itertext()).strip() for cell in tr] for tr in table.findall(".//tr")]
    header = rows[0]
    records = [dict(zip(header,row)) for row in rows[1:]]
    subjects = {(r["Dataset"],r["Subject"]):r for r in records[:-1]}
    if len(subjects)!=len(records)-1 or records[-1]["Dataset"]!="Total counts":
        raise ValueError("Duplicate participant or missing control total")
    total = records[-1]
    if len(subjects)!=int(total["Subject"]):
        raise ValueError("Participant count differs from the published total")
    for task in ("PAL runs","WS runs","FR runs"):
        if sum(int(r[task]) for r in subjects.values())!=int(total[task]):
            raise ValueError("Run total differs for "+task)
    repeated = [dict(site=site,subject=subject,language=r["Language (ISO 639-1)"],
                     pal=int(r["PAL runs"]),fr=int(r["FR runs"]),ws=int(r["WS runs"]))
                for (site,subject),r in subjects.items() if int(r["PAL runs"])>=2]
    return dict(participants=len(subjects),pal_runs=int(total["PAL runs"]),repeated=repeated,
                pal_runs_in_repeaters=sum(r["pal"] for r in repeated),
                possible_run_pairs=sum(comb(r["pal"],2) for r in repeated),
                reference_task_runs={task:sum(r[task] for r in repeated) for task in ("fr","ws")})


def word_counts(xlsx):
    from openpyxl import load_workbook
    workbook = load_workbook(xlsx,read_only=True,data_only=True)
    try:
        rows = workbook["List 1"].values
        languages = tuple(next(rows)[:3])
        if languages!=("Polish","Czech","Slovak"):
            raise ValueError("Unexpected language columns")
        forms = {lang:Counter() for lang in languages}
        rows_read = 0
        for cells in rows:
            if not any(v is not None for v in cells):
                continue
            if len(cells)<3 or any(not isinstance(v,str) or not v.strip() for v in cells[:3]):
                raise ValueError("Incomplete word triplet")
            for lang, word in zip(languages,cells):
                forms[lang][unicodedata.normalize("NFC",word.strip()).casefold()] += 1
            rows_read += 1
        return dict(complete_rows=rows_read,distinct_forms={k:len(v) for k,v in forms.items()},
                    duplicate_forms={k:sorted(w for w,n in v.items() if n>1) for k,v in forms.items()},
                    source_sha256=hashlib.sha256(xlsx.read_bytes()).hexdigest())
    finally:
        workbook.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("article","wordpool","catalog"):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    fields = json.loads(args.catalog.read_text())["fields"]
    if fields["doi"]["value"]!=DATA_DOI:
        raise ValueError("Wrong EBRAINS dataset version")
    result = dict(article_doi=ARTICLE_DOI,dataset_doi=DATA_DOI,access=fields["accessibility"]["value"],
                  published_runs=run_counts(args.article),wordpool=word_counts(args.wordpool),
                  trial_eligibility=None)
    print(json.dumps(result,sort_keys=True,indent=2))


if __name__=="__main__":
    main()
